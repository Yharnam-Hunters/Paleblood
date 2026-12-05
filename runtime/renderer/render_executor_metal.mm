/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Executes the renderer's ordered call record on Metal. GCN remains the common translator's
   input; SPIRV-Cross converts its SPIR-V, and Metal compiles MSL at runtime. The pool's second
   mapping stays alive through the buffer's deallocator, including a timed-out submission. */
#include "runtime/render_executor.h"
#include "runtime/gcn_spirv.h"
#include "runtime/gcn.h"
#include "runtime/render_calls.h"
#include "runtime/tiling.h"
#include "runtime/volume_tiling.h"

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <dispatch/dispatch.h>
#include "metal_fragment_quads.hpp"
#include "metal_fragment_read_range.hpp"
#include <cstddef>
#include <set>

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <memory>
#include <new>
#include <string>
#include <thread>
#include <utility>
#include <vector>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include "metal_rectangles.h"

enum { MAX_SHADERS = 256, MAX_PIPELINES = 256, MAX_TARGETS = 64, MAX_DIMENSION = 4096,
       MAX_IMAGES = 64, MAX_SAMPLERS = 64, USER_BYTES = GCN_USER_SGPR_MAX * 4, GCN_WAVE_LANES = 64, MAX_COMPUTE_GROUPS = 65535, THREAD_ID_XYZ = 2 };
enum { COLOR_10_11_11 = 0x6, COLOR_8_8_8_8 = 0xa, COLOR_16_16_16_16 = 0xc,
       NUMBER_UNORM = 0, NUMBER_SRGB = 6, NUMBER_FLOAT = 7, SWAP_STD = 0, SWAP_ALT = 1,
       PERSP_CENTER_ENA = 2, POS_X_FLOAT_ENA = 0x100, POS_Y_FLOAT_ENA = 0x200, FRONT_FACE_ENA = 0x1000, FRONT_FACE_ALL_BITS = 1u << 24,
       PIXEL_BARYCENTRIC_VGPRS = 2, VGT_INDEX_16 = 0, VGT_INDEX_32 = 1, DRAW_INITIATOR_DMA = 0, PM4_PREDICATE = 1,
       DST_SEL_IDENTITY = 4 | 5 << 3 | 6 << 6 | 7 << 9 };
enum { SPI_SHADER_FP16_ABGR = 4, SPI_SHADER_32_ABGR = 9, SPI_SHADER_4COMP = 4,
       CLIP_ENABLES = 0xff, CLIP_VECTOR_0 = 1 << 22, CLIP_VECTOR_1 = 1 << 23, PARAMETER_LIMIT = 32 };
enum { SHADER_EARLY_Z_THEN_LATE_Z = 1u << 4, SHADER_KILL_ENABLE = 1u << 6 };
struct MetalResourceBindings {
    unsigned image_count = 0, sampler_count = 0;
    gcn_image_binding images[GCN_MAX_IMAGES]{};
    gcn_resource_origin samplers[GCN_MAX_SAMPLERS]{};
    id<MTLTexture> textures[GCN_MAX_IMAGES]{};
    id<MTLSamplerState> states[GCN_MAX_SAMPLERS]{};
};
using MetalPixelInputs = std::array<uint32_t, GCN_PIXEL_INPUTS>;

struct MetalPixelResources : MetalResourceBindings {
    bool nondefault_lod = false;
    MetalPixelInputs input_controls{};
};
struct MetalComputeResources : MetalResourceBindings {
    rt_image_descriptor descriptors[GCN_MAX_IMAGES]{};
    rt_tiling layouts[GCN_MAX_IMAGES]{};
    rt_volume_tiling volumes[GCN_MAX_IMAGES]{};
    unsigned access[GCN_MAX_IMAGES]{};
};
struct MetalImage {
    std::array<uint32_t,RT_IMAGE_DESCRIPTOR_WORDS> words{};
    bool storage = false;
    id<MTLTexture> texture = nil, view = nil;
};
struct MetalSampler {
    std::array<uint32_t,4> words{};
    id<MTLSamplerState> state = nil;
};
/* Values baked into the vertex translation; draw instance count remains native dynamic state. */
struct MetalVertexInstancing {
    unsigned vgprs = 0;
    uint32_t step_rates[2] = {};
    unsigned step_rates_set = 0;
    bool operator==(const MetalVertexInstancing &other) const
    {
        return vgprs == other.vgprs && step_rates[0] == other.step_rates[0] &&
            step_rates[1] == other.step_rates[1] && step_rates_set == other.step_rates_set;
    }
};
struct MetalColorOutputs {
    unsigned declared = 0, enabled = 0;
    bool operator==(const MetalColorOutputs &other) const
    {
        return declared == other.declared && enabled == other.enabled;
    }
};
struct MetalShader {
    uint64_t code, callee;
    unsigned user, interface_control;
    unsigned required_parameters;
    uint32_t user_read;
    bool vertex, flip_y;
    MetalColorOutputs color_outputs;
    bool capture, vertex_only;
    MetalRectangleShader rectangle;
    MetalVertexInstancing instancing;
    std::vector<uint32_t> program, fetch;
    std::vector<gcn_image_binding> images;
    std::vector<gcn_resource_origin> samplers;
    MetalPixelInputs input_controls;
    std::vector<pb::MetalFragmentRead> removed_fragment_reads;
    id<MTLFunction> function;
};
struct MetalComputePipeline {
    uint64_t code;
    uint32_t local_size[3];
    unsigned user, thread_id_components;
    bool workgroup_x;
    uint32_t user_read;
    std::vector<uint32_t> program;
    std::vector<gcn_image_binding> images;
    id<MTLComputePipelineState> pipeline;
};
struct MetalTarget {
    uint64_t address;
    uint32_t width, height;
    MTLPixelFormat format;
    rt_tiling layout;
    id<MTLTexture> texture;
    bool initialized = false;
};
/* Only effective blend state belongs to a render pipeline. */
struct MetalBlend {
    bool enabled = false;
    MTLBlendFactor source = MTLBlendFactorOne, destination = MTLBlendFactorZero;
    MTLBlendFactor alpha_source = MTLBlendFactorOne, alpha_destination = MTLBlendFactorZero;
    bool operator==(const MetalBlend &other) const
    {
        return enabled == other.enabled && source == other.source && destination == other.destination &&
            alpha_source == other.alpha_source && alpha_destination == other.alpha_destination;
    }
};
struct MetalColorAttachment {
    MTLPixelFormat format = MTLPixelFormatInvalid;
    bool write = false;
    MetalBlend blend;
    bool operator==(const MetalColorAttachment &other) const
    {
        return format == other.format && write == other.write && blend == other.blend;
    }
};
using MetalColorAttachments = std::array<MetalColorAttachment,RT_COLOR_TARGETS>;
struct MetalPipeline {
    id<MTLFunction> vertex, pixel;
    MTLPixelFormat depth_format, stencil_format;
    bool rasterize;
    MetalColorAttachments colors;
    id<MTLRenderPipelineState> pipeline;
};
struct MetalState {
    rt_color_target colors[RT_COLOR_TARGETS] = {};
    unsigned bound_colors = 0;
    bool viewport_set = false, vertex_set = false, pixel_set = false;
    float scale[3] = {}, translate[3] = {};
    float zmin = 0, zmax = 1;
    rt_vertex_shader vertex{};
    rt_pixel_shader pixel{};
    MetalPixelInputs pixel_inputs = [] {
        MetalPixelInputs identity{};
        for (unsigned i = 0; i < identity.size(); ++i) identity[i] = i;
        return identity;
    }();
    rt_compute_shader compute{};
    bool compute_set = false;
    uint32_t compute_user[GCN_USER_SGPR_MAX] = {};
    uint32_t compute_user_set = 0;
    uint32_t user[2][GCN_USER_SGPR_MAX] = {};
    uint32_t user_set[2] = {};
    uint32_t depth_bounds[2] = {}; /* Independent raw DB_DEPTH_BOUNDS_MIN/MAX words. */
    uint32_t step_rates[2] = {}, step_rates_set = 0;
    uint32_t blend_control[RT_COLOR_TARGETS] = {}, blend_set = 0; /* CB_BLENDn_CONTROL and written bits */
    uint32_t clear_words[RT_COLOR_TARGETS][2] = {}; /* Raw CB_COLORn_CLEAR_WORD0/1. */
    uint32_t depth = 0, color_control = 0, target_mask = 0, primitive = 0, instances = 1;
    bool depth_set = false, color_control_set = false, target_mask_set = false, primitive_set = false;
    uint32_t shader_stages = 0; // The existing plain vertex/pixel host profile.
    uint32_t depth_words[9] = {}, depth_written = 0, depth_view = 0, render_control = 0;
    uint32_t htile_base = 0, htile_surface = 0, depth_clear = 0;
    bool htile_base_set = false, depth_clear_set = false;
    uint32_t stencil_control = 0, stencil_reference[2] = {};
    bool depth_view_set = false, stencil_control_set = false, stencil_reference_set[2] = {};
    uint32_t scissor_tl = 0, scissor_br = 0;
    bool scissor_tl_set = false, scissor_br_set = false;
    /* PA_SC_VPORT_SCISSOR_0_TL/BR and PA_SC_MODE_CNTL_0 (VPORT_SCISSOR_ENABLE) */
    uint32_t viewport_scissor_tl = 0, viewport_scissor_br = 0, mode_control = 0;
    bool viewport_scissor_set = false;
    uint32_t clip_control = 0; /* PA_CL_CLIP_CNTL; 0 until set: every plane clips */
    uint32_t index_type = 0, index_size = 0;
    uint64_t index_base = 0;
    bool index_type_set = false, index_base_set = false, index_size_set = false;
    bool index_base_current = false;
};
/* What each queue of the GPU keeps of its own (rt_executor_select_queue): the compute shader and its user data. */
struct MetalQueueState {
    rt_compute_shader compute{};
    bool compute_set = false;
    uint32_t compute_user[GCN_USER_SGPR_MAX] = {};
    uint32_t compute_user_set = 0;
};
/* The translator's ordinary stop word and the fragment adapter's atomic word must not alias. */
struct MetalShaderStops { uint32_t translated, fragment_quad; };
static_assert(offsetof(MetalShaderStops, fragment_quad) == sizeof(uint32_t));
static_assert(sizeof(MetalShaderStops) == 2 * sizeof(uint32_t));

struct rt_executor {
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    id<MTLBuffer> memory = nil;
    id<MTLBuffer> stop = nil;
    void *view = nullptr;
    uint64_t size = 0, guest_base = 0, address_offset = 0;
    bool failed = false;
    MetalState state;
    /* the compute state of the queues other than the one the calls come from: the running queue's is in state */
    MetalQueueState queue_states[RT_EXECUTOR_QUEUES];
    unsigned call_queue = RT_EXECUTOR_GRAPHICS_QUEUE;
    std::vector<MetalShader> shaders;
    std::vector<MetalComputePipeline> compute_pipelines;
    std::deque<MetalTarget> targets; /* Adding another slot keeps draw-local pointers valid. */
    std::vector<uint8_t> target_rows, image_rows;
    std::vector<MetalImage> images;
    std::vector<MetalSampler> samplers;
    std::vector<MetalPipeline> pipelines;
};
/* Own the new mapping until Metal has accepted it, including Objective-C exceptions. */
struct PoolMapping {
    void *address;
    size_t size;
    ~PoolMapping() { if (address != MAP_FAILED) munmap(address, size); }
};
static int failed(char *error, size_t size, const char *format, ...)
{
    if (error && size) {
        va_list args; va_start(args, format); std::vsnprintf(error, size, format, args); va_end(args);
    }
    return -1;
}

/* Validate the supported opaque-triangle profile using AMD GFX7 register fields. */
enum { DB_DEPTH_BOUNDS_MIN = 0xa008, DB_DEPTH_BOUNDS_MAX = 0xa009,
       DB_RENDER_CONTROL = 0xa000, DB_DEPTH_VIEW = 0xa002, DB_HTILE_DATA_BASE = 0xa005,
       DB_STENCIL_CLEAR = 0xa00a, DB_DEPTH_CLEAR = 0xa00b, DB_DEPTH_INFO = 0xa00f,
       DB_Z_INFO = 0xa010, DB_STENCIL_INFO = 0xa011, DB_DEPTH_SLICE = 0xa017, DB_HTILE_SURFACE = 0xa2af,
       CB_TARGET_MASK = 0xa08e, DB_STENCIL_CONTROL = 0xa10b, DB_STENCILREFMASK = 0xa10c,
       DB_STENCILREFMASK_BF = 0xa10d, CB_BLEND0_CONTROL = 0xa1e0, CB_BLEND7_CONTROL = 0xa1e7,
       DB_DEPTH_CONTROL = 0xa200, CB_COLOR_CONTROL = 0xa202, VGT_SHADER_STAGES_EN = 0xa2d5, VGT_PRIMITIVE_TYPE = 0xc242,
       CB_COLOR0_CLEAR_WORD0 = 0xa323, CB_COLOR_REGISTER_STRIDE = 15,
       VGT_INSTANCE_STEP_RATE_0 = 0xa2a8, VGT_INSTANCE_STEP_RATE_1 = 0xa2a9,
       PA_SC_SCREEN_SCISSOR_TL = 0xa00c, PA_SC_SCREEN_SCISSOR_BR = 0xa00d, SPI_PS_INPUT_CNTL_0 = 0xa191,
       PA_SC_VPORT_SCISSOR_0_TL = 0xa094, PA_SC_VPORT_SCISSOR_0_BR = 0xa095, PA_SC_VPORT_SCISSOR_LAST = 0xa0b3, PA_SC_MODE_CNTL_0 = 0xa292, PA_CL_CLIP_CNTL = 0xa204 };
/* PA_CL_CLIP_CNTL (gfx_7_2_sh_mask.h): CLIP_DISABLE, DX_RASTERIZATION_KILL, ZCLIP_NEAR_DISABLE, ZCLIP_FAR_DISABLE. Where z
   is not clipped the depth is clamped to the viewport's range: Metal's MTLDepthClipModeClamp, as the Vulkan executor's
   depth clamp (render_executor.c). */
enum { CLIP_DISABLE = 1u << 16, DX_RASTERIZATION_KILL = 1u << 22, ZCLIP_NEAR_DISABLE = 1u << 26, ZCLIP_FAR_DISABLE = 1u << 27 };
enum { BLEND_ENABLE = 0x40000000, STENCIL_ENABLE = 1, Z_ENABLE = 2, Z_WRITE_ENABLE = 4, DEPTH_BOUNDS_ENABLE = 8,
       COLOR_MODE_MASK = 0x70, COLOR_MODE_SHIFT = 4, CB_NORMAL = 1, ROP3_MASK = 0xff0000,
       ROP3_SHIFT = 16, ROP3_COPY = 0xcc, RGBA_MASK = 15, DI_PT_TRILIST = 4, DI_PT_TRISTRIP = 6, DI_PT_RECTLIST = 17 };
static int set_register(MetalState &state, uint32_t address, uint32_t value)
{
    switch (address) {
    case DB_DEPTH_BOUNDS_MIN: case DB_DEPTH_BOUNDS_MAX:
        state.depth_bounds[address - DB_DEPTH_BOUNDS_MIN] = value; return 0;
    case DB_DEPTH_CONTROL: state.depth = value; state.depth_set = true; return 0;
    case CB_COLOR_CONTROL: state.color_control = value; state.color_control_set = true; return 0;
    case CB_TARGET_MASK: state.target_mask = value; state.target_mask_set = true; return 0;
    case VGT_PRIMITIVE_TYPE: state.primitive = value; state.primitive_set = true; return 0;
    case VGT_INSTANCE_STEP_RATE_0: case VGT_INSTANCE_STEP_RATE_1: {
        const unsigned slot = address - VGT_INSTANCE_STEP_RATE_0;
        state.step_rates[slot] = value; state.step_rates_set |= 1u << slot; return 0;
    }
    case VGT_SHADER_STAGES_EN: state.shader_stages = value; return 0;
    case PA_SC_SCREEN_SCISSOR_TL: state.scissor_tl = value; state.scissor_tl_set = true; return 0;
    case PA_SC_SCREEN_SCISSOR_BR: state.scissor_br = value; state.scissor_br_set = true; return 0;
    case DB_DEPTH_VIEW: state.depth_view = value; state.depth_view_set = true; return 0;
    case DB_RENDER_CONTROL: state.render_control = value; return 0;
    case DB_STENCIL_CONTROL: state.stencil_control = value; state.stencil_control_set = true; return 0;
    case DB_STENCILREFMASK: case DB_STENCILREFMASK_BF: {
        const unsigned face = address - DB_STENCILREFMASK;
        state.stencil_reference[face] = value; state.stencil_reference_set[face] = true; return 0;
    }
    case DB_HTILE_DATA_BASE: state.htile_base = value; state.htile_base_set = true; return 0;
    case DB_HTILE_SURFACE: state.htile_surface = value; return 0;
    case DB_DEPTH_CLEAR: state.depth_clear = value; state.depth_clear_set = true; return 0;
    case DB_STENCIL_CLEAR: return 0; /* Stencil clears remain outside the draw profile. */
    case PA_CL_CLIP_CNTL: state.clip_control = value; return 0;
    case PA_SC_VPORT_SCISSOR_0_TL: state.viewport_scissor_tl = value; state.viewport_scissor_set = true; return 0;
    case PA_SC_VPORT_SCISSOR_0_BR: state.viewport_scissor_br = value; state.viewport_scissor_set = true; return 0;
    case PA_SC_MODE_CNTL_0: state.mode_control = value; return 0;
    default:
        if (address >= DB_DEPTH_INFO && address <= DB_DEPTH_SLICE) {
            const unsigned index = address - DB_DEPTH_INFO;
            state.depth_words[index] = value; state.depth_written |= 1u << index; return 0;
        }
        if (address >= CB_BLEND0_CONTROL && address <= CB_BLEND7_CONTROL) {
            const unsigned slot = address - CB_BLEND0_CONTROL;
            state.blend_control[slot] = value; state.blend_set |= 1u << slot; return 0;
        }
        /* GFX7 has two formatted clear words per target, fifteen registers apart. */
        if (address >= CB_COLOR0_CLEAR_WORD0 && address < CB_COLOR0_CLEAR_WORD0 + static_cast<unsigned>(RT_COLOR_TARGETS) * CB_COLOR_REGISTER_STRIDE &&
            (address - CB_COLOR0_CLEAR_WORD0) % CB_COLOR_REGISTER_STRIDE < 2) {
            const unsigned relative = address - CB_COLOR0_CLEAR_WORD0;
            state.clear_words[relative / CB_COLOR_REGISTER_STRIDE][relative % CB_COLOR_REGISTER_STRIDE] = value;
            return 0;
        }
        /* the other viewports' scissors: a draw uses viewport 0 */
        if (address > PA_SC_VPORT_SCISSOR_0_BR && address <= PA_SC_VPORT_SCISSOR_LAST) return 0;
        if (address >= SPI_PS_INPUT_CNTL_0 && address < SPI_PS_INPUT_CNTL_0 + unsigned(GCN_PIXEL_INPUTS)) {
            if (value & ~uint32_t(GCN_PS_INPUT_OFFSET_MASK)) return -1;
            state.pixel_inputs[address - SPI_PS_INPUT_CNTL_0] = value;
            return 0;
        }
        return -1;
    }
}

static unsigned color_nibble(uint32_t value, unsigned slot)
{
    return value >> (4 * slot) & RGBA_MASK;
}

/* GFX7 CB_BLENDn_CONTROL factors are not Metal enum ordinals. This bounded
   profile uses ADD with shared or independent RGB and alpha factors. */
static int blend_factor(unsigned factor, MTLBlendFactor &out, char *error, size_t size)
{
    enum { BLEND_ZERO = 0, BLEND_ONE = 1, BLEND_SRC_ALPHA = 4, BLEND_ONE_MINUS_SRC_ALPHA = 5 };
    switch (factor) {
    case BLEND_ZERO: out = MTLBlendFactorZero; return 0;
    case BLEND_ONE: out = MTLBlendFactorOne; return 0;
    case BLEND_SRC_ALPHA: out = MTLBlendFactorSourceAlpha; return 0;
    case BLEND_ONE_MINUS_SRC_ALPHA: out = MTLBlendFactorOneMinusSourceAlpha; return 0;
    default: return failed(error,size,"blending factor %u is outside the Metal ADD profile",factor);
    }
}
static int blend_state(const MetalState &state, unsigned slot, MetalBlend &out, char *error, size_t size)
{
    if (!(state.blend_set & (1u << slot)) || !(state.blend_control[slot] & BLEND_ENABLE)) return 0;
    enum { FACTOR_MASK = 0x1f, COLOR_COMB_SHIFT = 5, COLOR_DEST_SHIFT = 8,
           COMB_MASK = 7, COMB_DST_PLUS_SRC = 0, RESERVED_MASK = 7u << 13,
           ALPHA_SOURCE_SHIFT = 16, ALPHA_COMB_SHIFT = 21, ALPHA_DEST_SHIFT = 24,
           SEPARATE_ALPHA_BLEND = 1u << 29, DISABLE_ROP3 = 1u << 31 };
    const uint32_t control = state.blend_control[slot];
    if (control & DISABLE_ROP3) return failed(error,size,"blending DISABLE_ROP3 is outside the Metal ADD profile");
    if (control & RESERVED_MASK) return failed(error,size,"blending has unmodeled reserved CB_BLEND%u_CONTROL bits",slot);
    if ((control >> COLOR_COMB_SHIFT & COMB_MASK) != COMB_DST_PLUS_SRC)
        return failed(error,size,"blending operation is outside the Metal ADD profile");
    if (blend_factor(control & FACTOR_MASK,out.source,error,size) ||
        blend_factor(control >> COLOR_DEST_SHIFT & FACTOR_MASK,out.destination,error,size)) return -1;
    out.alpha_source = out.source;
    out.alpha_destination = out.destination;
    if (control & SEPARATE_ALPHA_BLEND) {
        if ((control >> ALPHA_COMB_SHIFT & COMB_MASK) != COMB_DST_PLUS_SRC)
            return failed(error,size,"separate alpha blending operation is outside the Metal ADD profile");
        if (blend_factor(control >> ALPHA_SOURCE_SHIFT & FACTOR_MASK,out.alpha_source,error,size) ||
            blend_factor(control >> ALPHA_DEST_SHIFT & FACTOR_MASK,out.alpha_destination,error,size)) return -1;
    }
    /* Inactive alpha fields retain the shared effective factors and cache identity. */
    out.enabled = true;
    return 0;
}

/* Validate the supported state. A zero colour mask still executes shaders and their writes. */
static int check_state(const MetalState &state, char *error, size_t size)
{
    if (state.shader_stages != 0)
        return failed(error, size, "VGT_SHADER_STAGES_EN 0x%08x: only the plain vertex/pixel path is drawn yet",
                      static_cast<unsigned>(state.shader_stages));
    if (state.clip_control & DX_RASTERIZATION_KILL)
        return failed(error, size, "a draw with rasterization killed (PA_CL_CLIP_CNTL %#x): not drawn yet", state.clip_control);
    if (state.primitive_set && state.primitive != DI_PT_TRILIST && state.primitive != DI_PT_TRISTRIP && state.primitive != DI_PT_RECTLIST)
        return failed(error, size, "primitive type %u: only triangle lists, strips and rectangle lists are drawn yet", state.primitive);
    if (state.depth_set && (state.depth & DEPTH_BOUNDS_ENABLE))
        return failed(error, size, "depth bounds testing (DB_DEPTH_CONTROL.DEPTH_BOUNDS_ENABLE) is not drawn yet");
    if (state.primitive_set && state.primitive == DI_PT_RECTLIST && state.instances > 1)
        return failed(error, size, "rectangle-list instancing is outside this Metal profile");
    if (state.color_control_set) {
        const uint32_t mode = (state.color_control & COLOR_MODE_MASK) >> COLOR_MODE_SHIFT;
        const uint32_t rop = (state.color_control & ROP3_MASK) >> ROP3_SHIFT;
        if (mode != 0 && (mode != CB_NORMAL || rop != ROP3_COPY))
            return failed(error, size, "colour mode %u, raster operation %#x: only normal copies are drawn yet", mode, rop);
    }
    return 0;
}

static int shader_profile(const MetalState &state, unsigned &exports, char *error, size_t size)
{
    if (state.vertex.vgpr_inputs > 3)
        return failed(error, size, "vertex input VGPR profile %u exceeds VGPR_COMP_CNT", state.vertex.vgpr_inputs);
    if (state.vertex.vgprs <= state.vertex.vgpr_inputs || state.vertex.vgprs > 256)
        return failed(error, size, "vertex input profile %u exceeds its declared VGPR allocation %u",
                      state.vertex.vgpr_inputs, state.vertex.vgprs);
    if (state.vertex.user_sgprs > GCN_USER_SGPR_MAX || (state.pixel.code && state.pixel.user_sgprs > GCN_USER_SGPR_MAX))
        return failed(error, size, "shader user SGPR count exceeds the modeled user-data range");
    if (state.vertex.user_sgprs > state.vertex.sgprs || (state.pixel.code && state.pixel.user_sgprs > state.pixel.sgprs))
        return failed(error, size, "shader user SGPR count exceeds its declared allocation");
    const uint32_t control = state.vertex.output_control;
    if (control & ~(CLIP_ENABLES | CLIP_VECTOR_0 | CLIP_VECTOR_1))
        return failed(error, size, "PA_CL_VS_OUT_CNTL misc or cull outputs are not modeled");
    if (((control & 0xf) && !(control & CLIP_VECTOR_0)) || ((control & 0xf0) && !(control & CLIP_VECTOR_1)))
        return failed(error, size, "PA_CL_VS_OUT_CNTL enables clip distances without their export vector");
    uint32_t position_format = SPI_SHADER_4COMP;
    if (control & CLIP_VECTOR_0) position_format = position_format << 4 | SPI_SHADER_4COMP;
    if (control & CLIP_VECTOR_1) position_format = position_format << 4 | SPI_SHADER_4COMP;
    if (state.vertex.position_format != position_format)
        return failed(error, size, "SPI_SHADER_POS_FORMAT must declare float4 position and enabled clip vectors");
    if (!state.pixel.code) return 0;
    const uint32_t inputs = state.pixel.input_address;
    const uint32_t supported_inputs = PERSP_CENTER_ENA | POS_X_FLOAT_ENA | POS_Y_FLOAT_ENA | FRONT_FACE_ENA;
    if (state.pixel.input_enable != inputs || !(inputs & PERSP_CENTER_ENA) || (inputs & ~supported_inputs) ||
        ((inputs & FRONT_FACE_ENA) && (inputs & (POS_X_FLOAT_ENA | POS_Y_FLOAT_ENA))))
        return failed(error, size, "pixel inputs enable %#x/address %#x: expected matching perspective-center inputs with either window X/Y or front face",
            state.pixel.input_enable, inputs);
    const unsigned incoming_vgprs = PIXEL_BARYCENTRIC_VGPRS + ((inputs & POS_X_FLOAT_ENA) != 0) + ((inputs & POS_Y_FLOAT_ENA) != 0) + ((inputs & FRONT_FACE_ENA) != 0);
    if (state.pixel.vgprs < incoming_vgprs)
        return failed(error, size, "pixel shader incoming inputs require %u VGPRs; allocation declares %u", incoming_vgprs, state.pixel.vgprs);
    if (state.pixel.depth_format) return failed(error, size, "pixel depth exports are not modeled");
    for (unsigned slot = 0; slot < RT_COLOR_TARGETS; ++slot) {
        const unsigned format = color_nibble(state.pixel.color_formats,slot);
        const unsigned channels = color_nibble(state.pixel.color_mask,slot);
        if (format && format != SPI_SHADER_FP16_ABGR && format != SPI_SHADER_32_ABGR)
            return failed(error,size,"SPI_SHADER_COL_FORMAT slot %u must select FP16_ABGR or 32_ABGR",slot);
        if (channels != (format ? RGBA_MASK : 0u))
            return failed(error,size,"CB_SHADER_MASK slot %u must match the RGBA export format",slot);
        if (format) exports |= 1u << slot;
    }
    if (state.pixel.interpolated > PARAMETER_LIMIT)
        return failed(error, size, "SPI_PS_IN_CONTROL exceeds the modeled parameter range");
    if ((state.pixel.barycentric_control & ~FRONT_FACE_ALL_BITS) ||
        (state.pixel.barycentric_control && !(inputs & FRONT_FACE_ENA)))
        return failed(error,size,"SPI_BARYC_CNTL requires a modeled front-face encoding");
    /* Z_ORDER=0/1 are unforced preferences with late fallback; KILL_ENABLE
       declares possible killing, while the program's EXEC/VM exports implement it.
       Ordinary fragment execution preserves storage effects and discard semantics.
       No EarlyFragmentTests mode is inferred. DB_RENDER_OVERRIDE remains rejected
       by register admission, so it cannot force this preference. */
    const uint32_t supported_shader_control = SHADER_EARLY_Z_THEN_LATE_Z | SHADER_KILL_ENABLE;
    if (state.pixel.depth_control & ~supported_shader_control)
        return failed(error, size, "DB_SHADER_CONTROL %#x: only unforced late/early-then-late preferences and the kill declaration are modeled",
            state.pixel.depth_control);
    return 0;
}

/* AMD CIK 3D registers, PA_SC_SCREEN_SCISSOR_TL/BR: signed 16-bit fields, negatives clamp
   to zero, upper-left inclusive and bottom-right exclusive. WINDOW_OFFSET does not apply.
   Intersect with the image because Metal requires a scissor wholly within its attachment. */
static int screen_scissor(const MetalState &state, uint32_t width, uint32_t height, MTLScissorRect &rect,
                          char *error, size_t size)
{
    rect = {0, 0, width, height};
    if (!state.scissor_tl_set && !state.scissor_br_set) return 0;
    if (!state.scissor_tl_set || !state.scissor_br_set)
        return failed(error, size, "screen scissor requires both TL and BR registers");
    auto signed_field = [](uint32_t word, unsigned shift) {
        int32_t value = static_cast<int32_t>(word >> shift & 0xffff);
        return value >= 0x8000 ? value - 0x10000 : value;
    };
    int32_t left = signed_field(state.scissor_tl, 0), top = signed_field(state.scissor_tl, 16);
    int32_t right = signed_field(state.scissor_br, 0), bottom = signed_field(state.scissor_br, 16);
    if (left > 16383 || top > 16383 || right > 16384 || bottom > 16384)
        return failed(error, size, "screen scissor coordinate exceeds AMD's documented range");
    left = std::clamp(left, 0, static_cast<int32_t>(width));
    top = std::clamp(top, 0, static_cast<int32_t>(height));
    right = std::clamp(right, 0, static_cast<int32_t>(width));
    bottom = std::clamp(bottom, 0, static_cast<int32_t>(height));
    rect = {static_cast<NSUInteger>(left), static_cast<NSUInteger>(top),
        static_cast<NSUInteger>(std::max(0, right - left)), static_cast<NSUInteger>(std::max(0, bottom - top))};
    return 0;
}

/* AMD CIK 3D registers, PA_SC_VPORT_SCISSOR_0_TL/BR: x in bits 0-14, y in 16-30, WINDOW_OFFSET_DISABLE in
   bit 31 of TL, the bottom right exclusive; on with PA_SC_MODE_CNTL_0's VPORT_SCISSOR_ENABLE (bit 1). The
   rectangle narrows the screen scissor's. One that takes the window offset is not drawn yet. */
static int viewport_scissor(const MetalState &state, MTLScissorRect &rect, char *error, size_t size)
{
    enum { VPORT_SCISSOR_ENABLE = 2, COORDINATE_MASK = 0x7fff, Y_SHIFT = 16 };
    constexpr uint32_t window_offset_disable = 1u << 31;
    if (!(state.mode_control & VPORT_SCISSOR_ENABLE) || !state.viewport_scissor_set) return 0;
    if (!(state.viewport_scissor_tl & window_offset_disable))
        return failed(error, size, "a viewport scissor that takes the window offset: not drawn yet");
    const NSUInteger left = std::max<NSUInteger>(rect.x, state.viewport_scissor_tl & COORDINATE_MASK);
    const NSUInteger top = std::max<NSUInteger>(rect.y, state.viewport_scissor_tl >> Y_SHIFT & COORDINATE_MASK);
    const NSUInteger right = std::min<NSUInteger>(rect.x + rect.width, state.viewport_scissor_br & COORDINATE_MASK);
    const NSUInteger bottom = std::min<NSUInteger>(rect.y + rect.height, state.viewport_scissor_br >> Y_SHIFT & COORDINATE_MASK);
    rect = {std::min(left, rect.x + rect.width), std::min(top, rect.y + rect.height), right > left ? right - left : 0, bottom > top ? bottom - top : 0};
    return 0;
}

extern "C" int rt_executor_open(const rt_executor_memory *memory, rt_executor **out, char *error, size_t error_size)
{
    if (!memory || !out || memory->fd < 0 || !memory->size || memory->size > SIZE_MAX ||
        memory->guest_base > UINT64_MAX - memory->size || memory->size % static_cast<uint64_t>(getpagesize()))
        return failed(error, error_size, "require a destination, a page-sized pool and a non-overflowing guest range");
    struct stat info{};
    if (fstat(memory->fd, &info) || info.st_size < 0 || static_cast<uint64_t>(info.st_size) < memory->size)
        return failed(error, error_size, "pool descriptor is smaller than the declared memory");
    @autoreleasepool {
      try {
        @try {
            if (@available(macOS 15.0, *)) {} else
                return failed(error, error_size, "Metal executor requires macOS 15 or later");
            auto next = std::make_unique<rt_executor>();
            next->device = MTLCreateSystemDefaultDevice();
            if (!next->device || !next->device.hasUnifiedMemory)
                return failed(error, error_size, "Metal executor requires a unified-memory device");
            if (memory->size > next->device.maxBufferLength)
                return failed(error, error_size, "pool exceeds the device's maximum buffer length");
            next->queue = [next->device newCommandQueue];
            if (!next->queue) return failed(error, error_size, "Metal command queue allocation failed");
            PoolMapping mapping{mmap(nullptr, static_cast<size_t>(memory->size), PROT_READ | PROT_WRITE,
                                     MAP_SHARED, memory->fd, 0), static_cast<size_t>(memory->size)};
            if (mapping.address == MAP_FAILED) return failed(error, error_size, "pool mapping failed");
            next->memory = [next->device newBufferWithBytesNoCopy:mapping.address length:static_cast<NSUInteger>(memory->size)
                options:MTLResourceStorageModeShared deallocator:^(void *pointer, NSUInteger length) { munmap(pointer, length); }];
            if (!next->memory) return failed(error, error_size, "Metal refused the pool mapping");
            next->view = mapping.address;
            mapping.address = MAP_FAILED;
            next->size = memory->size; next->guest_base = memory->guest_base;
            if (!next->memory.gpuAddress) return failed(error, error_size, "the device did not expose the pool's GPU address");
            next->address_offset = next->memory.gpuAddress - memory->guest_base;
            next->stop = [next->device newBufferWithLength:sizeof(MetalShaderStops) options:MTLResourceStorageModeShared];
            if (!next->stop || !next->stop.gpuAddress) return failed(error, error_size, "Metal runtime stop-word allocation failed");
            std::memset(next->stop.contents, 0, sizeof(MetalShaderStops));
            *out = next.release();
            return 0;
        } @catch (NSException *exception) { return failed(error, error_size, "%s", exception.reason.UTF8String); }
      } catch (const std::exception &exception) { return failed(error, error_size, "Metal allocation: %s", exception.what()); }
    }
}

static MTLPixelFormat target_format(const rt_color_target &color, unsigned &element_bytes)
{
    element_bytes = 4;
    if (color.format == COLOR_8_8_8_8 && color.component_swap <= SWAP_ALT) {
        if (color.number_type == NUMBER_UNORM)
            return color.component_swap == SWAP_STD ? MTLPixelFormatRGBA8Unorm : MTLPixelFormatBGRA8Unorm;
        if (color.number_type == NUMBER_SRGB)
            return color.component_swap == SWAP_STD ? MTLPixelFormatRGBA8Unorm_sRGB : MTLPixelFormatBGRA8Unorm_sRGB;
    }
    if (color.number_type == NUMBER_FLOAT && color.component_swap == SWAP_STD) {
        /* The 11-bit red/green channels occupy the low bits, as in the Vulkan mapping. */
        if (color.format == COLOR_10_11_11) return MTLPixelFormatRG11B10Float;
        if (color.format == COLOR_16_16_16_16) {
            element_bytes = 8;
            return MTLPixelFormatRGBA16Float;
        }
    }
    return MTLPixelFormatInvalid;
}

static MetalTarget *target_for(rt_executor *x, const rt_color_target &color, char *error, size_t size)
{
    unsigned element_bytes;
    const MTLPixelFormat format = target_format(color,element_bytes);
    if (format == MTLPixelFormatInvalid)
        return failed(error, size, "render target format %#x, number type %u, swap %u is not drawn yet",
                      color.format, color.number_type, color.component_swap), nullptr;
    if (color.samples != 1 || color.first_slice || color.last_slice || color.compression)
        return failed(error, size, "multisample, layered or compressed render targets are not drawn yet"), nullptr;
    if (!color.pitch || !color.height || color.pitch > MAX_DIMENSION || color.height > MAX_DIMENSION)
        return failed(error, size, "render target dimensions exceed the executor's 1..4096 profile"), nullptr;
    rt_tiling layout{}; char reason[256] = {};
    if (rt_tiling_layout(color.tile_mode_index, element_bytes, color.pitch, color.height, &layout, reason, sizeof reason))
        return failed(error, size, "render target layout: %s", reason), nullptr;
    const uint64_t span = rt_tiling_size(&layout, 1);
    if (color.address < x->guest_base || color.address - x->guest_base > x->size ||
        span > x->size - (color.address - x->guest_base))
        return failed(error, size, "render target is outside the GPU-visible pool"), nullptr;
    for (auto &target : x->targets) if (target.address == color.address) {
        if (target.width != color.pitch || target.height != color.height || target.format != format ||
            target.layout.tiling_index != color.tile_mode_index)
            return failed(error, size, "a render target changed size, format or tiling; reallocation is not supported"), nullptr;
        return &target;
    }
    if (x->targets.size() == MAX_TARGETS) return failed(error, size, "render target cache is full"), nullptr;
    MTLTextureDescriptor *descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
        width:color.pitch height:color.height mipmapped:NO];
    descriptor.storageMode = MTLStorageModeShared;
    descriptor.usage = MTLTextureUsageRenderTarget;
    descriptor.allowGPUOptimizedContents = NO;
    id<MTLTexture> texture = [x->device newTextureWithDescriptor:descriptor];
    if (!texture) return failed(error, size, "render target allocation failed"), nullptr;
    x->targets.push_back({color.address, color.pitch, color.height, format, layout, texture, false});
    return &x->targets.back();
}

/* Every draw loads the guest memory it will preserve and publishes completed pixels back to
   that same memory. This synchronous path makes CPU, buffer, compute and overlapping-target
   accesses observe one backing store without a second dirty-image lifetime. Encoded bytes
   keep their native channel order and element width, including float attachments. */
static void load_target(rt_executor *x, const MetalTarget &target, const uint32_t *clear = nullptr)
{
    const size_t row = static_cast<size_t>(target.width) * target.layout.element_bytes;
    x->target_rows.resize(row * target.height);
    if (clear) {
        for (size_t offset = 0; offset < x->target_rows.size(); offset += sizeof(uint32_t))
            std::memcpy(x->target_rows.data() + offset,clear,sizeof(uint32_t));
    } else {
        const auto *tiled = static_cast<const uint8_t *>(x->view) + target.address - x->guest_base;
        rt_tiling_detile(&target.layout, tiled, x->target_rows.data(), target.width, target.height, 1);
    }
    [target.texture replaceRegion:MTLRegionMake2D(0, 0, target.width, target.height) mipmapLevel:0
        withBytes:x->target_rows.data() bytesPerRow:row];
}

static void store_target(rt_executor *x, const MetalTarget &target)
{
    const size_t row = static_cast<size_t>(target.width) * target.layout.element_bytes;
    x->target_rows.resize(row * target.height);
    [target.texture getBytes:x->target_rows.data() bytesPerRow:row
        fromRegion:MTLRegionMake2D(0, 0, target.width, target.height) mipmapLevel:0];
    auto *tiled = static_cast<uint8_t *>(x->view) + target.address - x->guest_base;
    rt_tiling_tile(&target.layout, x->target_rows.data(), tiled, target.width, target.height, 1);
}

/* All stages use the same pointer ABI, push-constant binding and safe MSL math. */
static id<MTLFunction> compile_msl(rt_executor *x, MetalCompiler &compiler,
                                  spv::ExecutionModel stage, bool flip_y, char *error, size_t error_size,
                                  const MetalResourceBindings *resources = nullptr, MetalRectangleShader *rectangle = nullptr)
{
    auto options = compiler.get_msl_options(); options.set_msl_version(2, 3); options.texture_1D_as_2D = true;
    compiler.set_msl_options(options);
    auto common = compiler.get_common_options(); common.vertex.flip_vert_y = stage == spv::ExecutionModelVertex && flip_y;
    compiler.set_common_options(common);
    spirv_cross::MSLResourceBinding binding{};
    binding.stage = stage; binding.desc_set = spirv_cross::ResourceBindingPushConstantDescriptorSet;
    binding.binding = spirv_cross::ResourceBindingPushConstantBinding; binding.msl_buffer = 0;
    compiler.add_msl_resource_binding(binding);
    if (resources) {
        for (unsigned i = 0; i < resources->image_count; ++i) {
            spirv_cross::MSLResourceBinding image{}; image.stage = stage; image.desc_set = 0;
            image.binding = i; image.msl_texture = i; compiler.add_msl_resource_binding(image);
        }
        for (unsigned i = 0; i < resources->sampler_count; ++i) {
            spirv_cross::MSLResourceBinding sampler{}; sampler.stage = stage; sampler.desc_set = 0;
            sampler.binding = resources->image_count + i; sampler.msl_sampler = i; compiler.add_msl_resource_binding(sampler);
        }
    }
    const auto entries = compiler.get_entry_points_and_stages();
    if (entries.size() != 1 || entries[0].execution_model != stage)
        return failed(error, error_size, "translated shader entry point does not match its stage"), nil;
    if (rectangle) rectangle_capture_options(compiler);
    std::string source = compiler.compile();
    if (rectangle) source += rectangle_raster_source(compiler,flip_y,*rectangle);
    const std::string entry = compiler.get_cleansed_entry_point_name(entries[0].name, stage);
    MTLCompileOptions *metal_options = [MTLCompileOptions new];
    metal_options.languageVersion = MTLLanguageVersion2_3;
    if (@available(macOS 15.0, *)) metal_options.mathMode = MTLMathModeSafe;
    else return failed(error, error_size, "safe MSL math requires macOS 15 or later"), nil;
    NSError *failure = nil;
    id<MTLLibrary> library = [x->device newLibraryWithSource:[NSString stringWithUTF8String:source.c_str()]
        options:metal_options error:&failure];
    if (!library) return failed(error, error_size, "MSL compilation: %s", failure.localizedDescription.UTF8String), nil;
    id<MTLFunction> function = [library newFunctionWithName:[NSString stringWithUTF8String:entry.c_str()]];
    if (!function) return failed(error, error_size, "compiled MSL entry point is missing"), nil;
    if (rectangle) {
        rectangle->raster = [library newFunctionWithName:@"pb_rectangle_raster"];
        if (!rectangle->raster) return failed(error,error_size,"rectangle raster entry point is missing"), nil;
    }
    return function;
}

/* A physical zero in the backing array does not establish an incoming user SGPR's value. */
static int check_user_data(const char *stage, uint32_t required, uint32_t written, char *error, size_t size)
{
    const uint32_t missing = required & ~written;
    if (missing) return failed(error, size, "%s shader reads unset user data %#x", stage, missing);
    return 0;
}

/* The common bounded decoder includes the final s_endpgm or fetch return. The common
   translator then checks the fetch program's straight-line call contract. */
struct MetalProgram {
    uint64_t address = 0;
    const uint32_t *words = nullptr;
    size_t dwords = 0;
};
static int program_view(rt_executor *x, uint64_t address, bool fetch, MetalProgram &program, char *error, size_t size)
{
    if (address < x->guest_base || address - x->guest_base >= x->size || address % sizeof(uint32_t))
        return failed(error, size, "%s shader code is outside the GPU-visible pool or unaligned", fetch ? "fetch" : "draw");
    const auto *words = reinterpret_cast<const uint32_t *>(static_cast<const uint8_t *>(x->view) + address - x->guest_base);
    const size_t available = static_cast<size_t>((x->size - (address - x->guest_base)) / sizeof(uint32_t));
    const long length = gcn_program_dwords(words, available);
    if (length <= 0) return failed(error, size, "%s shader has no complete GFX7 program", fetch ? "fetch" : "draw");
    program = {address, words, static_cast<size_t>(length)};
    return 0;
}

/* Resolve the call from this draw's vertex data before consulting the shader cache. A stale
   or partially written target must not cause a CPU read through an unrelated address. */
static int vertex_callee(rt_executor *x, const MetalProgram &program, unsigned user,
                         const uint32_t *data, uint32_t written, MetalProgram &callee,
                         uint32_t &target_read, char *error, size_t size)
{
    unsigned pair = 0; char reason[256] = {};
    const int calls = gcn_call_sgpr(program.words, program.dwords, &pair, reason, sizeof reason);
    if (calls < 0) return failed(error, size, "vertex fetch call: %s", reason);
    if (!calls) return 0;
    if (pair + 2 > user) return failed(error, size, "vertex fetch target s[%u:%u] is outside its user data", pair, pair + 1);
    target_read = 3u << pair;
    if (check_user_data("vertex fetch target", target_read, written, error, size)) return -1;
    constexpr uint32_t pointer_high_mask = 0xffff; /* GCN's 48-bit program address. */
    const uint64_t address = (static_cast<uint64_t>(data[pair + 1] & pointer_high_mask) << 32) | data[pair];
    return program_view(x, address, true, callee, error, size);
}

/* Image bindings use common descriptor origins and mip placement. Re-read descriptors and
   texels at each draw/dispatch: guest buffer stores and CPU writes share the pool. */
static bool same_origin(const gcn_resource_origin &a, const gcn_resource_origin &b)
{
    return a.from_memory == b.from_memory && a.sgpr == b.sgpr && a.pointer_sgpr == b.pointer_sgpr && a.offset == b.offset;
}
static bool same_images(const std::vector<gcn_image_binding> &stored, const gcn_image_binding *images, unsigned count)
{
    if (stored.size() != count) return false;
    for (unsigned i = 0; i < count; ++i) {
        const auto &a = stored[i], &b = images[i];
        if (!same_origin(a.origin,b.origin) || a.dim != b.dim || a.arrayed != b.arrayed || a.type != b.type ||
            a.components != b.components || a.sampled != b.sampled || a.cube != b.cube ||
            a.swizzle != b.swizzle || a.null_descriptor != b.null_descriptor || a.unmapped != b.unmapped) return false;
    }
    return true;
}
static bool same_pixel_resources(const MetalShader &shader, const MetalPixelResources *resources)
{
    const unsigned images = resources ? resources->image_count : 0, samplers = resources ? resources->sampler_count : 0;
    if (resources && shader.input_controls != resources->input_controls) return false;
    if (!same_images(shader.images,resources ? resources->images : nullptr,images) || shader.samplers.size() != samplers) return false;
    for (unsigned i = 0; i < samplers; ++i) if (!same_origin(shader.samplers[i],resources->samplers[i])) return false;
    return true;
}

/* Resolve host-observed descriptors from the same declared, written SGPRs as the shader. */
static int descriptor_words(rt_executor *x, const gcn_resource_origin &origin, const uint32_t *user,
                            unsigned declared, uint32_t written, const char *stage,
                            uint32_t *words, unsigned count, char *error, size_t size)
{
    const unsigned first = origin.from_memory ? origin.pointer_sgpr : origin.sgpr, width = origin.from_memory ? 2 : count;
    if (first > declared || width > declared - first)
        return failed(error,size,"%s descriptor is outside its declared user data",stage);
    const uint32_t slots = ((1u << width) - 1) << first;
    if (slots & ~written) return failed(error,size,"%s descriptor reads unset user data %#x",stage,slots & ~written);
    if (!origin.from_memory) {
        std::memcpy(words,user + first,count * sizeof(uint32_t));
        return 0;
    }
    const uint64_t pointer = static_cast<uint64_t>(user[first + 1] & 0xffffu) << 32 | user[first];
    const uint64_t address = pointer + origin.offset, bytes = count * sizeof(uint32_t);
    if (address % sizeof(uint32_t) || address < x->guest_base || address - x->guest_base > x->size ||
        bytes > x->size - (address - x->guest_base))
        return failed(error,size,"%s descriptor is outside the GPU-visible pool or unaligned",stage);
    std::memcpy(words,static_cast<const uint8_t *>(x->view) + address - x->guest_base,static_cast<size_t>(bytes));
    return 0;
}

struct MetalImageFormat {
    uint32_t data_format, number_format;
    MTLPixelFormat metal;
    gcn_image_sample_type type;
    unsigned components, bytes, block;
};
/* DATA_FORMAT/NUM_FORMAT pairs are the common renderer's established GFX7 table. */
static const MetalImageFormat image_formats[] = {
    {1,0,MTLPixelFormatR8Unorm,GCN_IMAGE_FLOAT,1,1,1}, {3,0,MTLPixelFormatRG8Unorm,GCN_IMAGE_FLOAT,2,2,1},
    {4,7,MTLPixelFormatR32Float,GCN_IMAGE_FLOAT,1,4,1}, {4,4,MTLPixelFormatR32Uint,GCN_IMAGE_UINT,1,4,1},
    {4,5,MTLPixelFormatR32Sint,GCN_IMAGE_SINT,1,4,1}, {11,7,MTLPixelFormatRG32Float,GCN_IMAGE_FLOAT,2,8,1},
    {14,7,MTLPixelFormatRGBA32Float,GCN_IMAGE_FLOAT,4,16,1}, {10,0,MTLPixelFormatRGBA8Unorm,GCN_IMAGE_FLOAT,4,4,1},
    {10,4,MTLPixelFormatRGBA8Uint,GCN_IMAGE_UINT,4,4,1}, {10,9,MTLPixelFormatRGBA8Unorm_sRGB,GCN_IMAGE_FLOAT,4,4,1},
    {35,0,MTLPixelFormatBC1_RGBA,GCN_IMAGE_FLOAT,4,8,4}, {35,9,MTLPixelFormatBC1_RGBA_sRGB,GCN_IMAGE_FLOAT,4,8,4},
    {36,0,MTLPixelFormatBC2_RGBA,GCN_IMAGE_FLOAT,4,16,4}, {36,9,MTLPixelFormatBC2_RGBA_sRGB,GCN_IMAGE_FLOAT,4,16,4},
    {37,0,MTLPixelFormatBC3_RGBA,GCN_IMAGE_FLOAT,4,16,4}, {37,9,MTLPixelFormatBC3_RGBA_sRGB,GCN_IMAGE_FLOAT,4,16,4},
    {38,0,MTLPixelFormatBC4_RUnorm,GCN_IMAGE_FLOAT,1,8,4}, {38,1,MTLPixelFormatBC4_RSnorm,GCN_IMAGE_FLOAT,1,8,4},
    {39,0,MTLPixelFormatBC5_RGUnorm,GCN_IMAGE_FLOAT,2,16,4}, {39,1,MTLPixelFormatBC5_RGSnorm,GCN_IMAGE_FLOAT,2,16,4},
    {41,0,MTLPixelFormatBC7_RGBAUnorm,GCN_IMAGE_FLOAT,4,16,4}, {41,9,MTLPixelFormatBC7_RGBAUnorm_sRGB,GCN_IMAGE_FLOAT,4,16,4},
};
static const MetalImageFormat *image_format(const rt_image_descriptor &d, char *error, size_t size)
{
    for (const auto &format : image_formats)
        if (d.data_format == format.data_format && d.num_format == format.number_format) return &format;
    failed(error, size, "image DATA_FORMAT %u, NUM_FORMAT %u is not modeled", d.data_format, d.num_format);
    return nullptr;
}

/* A bounded common-renderer policy: R8's physical red component appears in one
   logical slot and the remaining slots are constants. Other mappings retain their
   existing profile; native storage views always keep physical channel order. */
static bool storage_r8_projection(const rt_image_descriptor &d)
{
    const bool dimension = d.type == RT_IMAGE_1D || d.type == RT_IMAGE_2D ||
        d.type == RT_IMAGE_1D_ARRAY || d.type == RT_IMAGE_2D_ARRAY;
    if (!dimension || d.data_format != 1 || d.num_format != 0) return false;
    unsigned red = 0;
    for (unsigned i = 0; i < 4; ++i) {
        const unsigned select = d.swizzle >> (3 * i) & 7;
        if (select == 4) ++red;
        else if (select > 1) return false;
    }
    return red == 1;
}

static id<MTLTexture> image_for(rt_executor *x, const uint32_t words[RT_IMAGE_DESCRIPTOR_WORDS],
                                const rt_image_descriptor &d, const MetalImageFormat &format, bool storage, rt_tiling *storage_layout,
                                rt_volume_tiling *storage_volume,
                                char *error, size_t size)
{
    const char *stage = storage ? "compute" : "pixel";
    const bool one_d = d.type == RT_IMAGE_1D || d.type == RT_IMAGE_1D_ARRAY;
    const bool sampled_cube = !storage && d.type == RT_IMAGE_CUBE;
    constexpr uint32_t cube_faces = 6;
    /* As in the common sampled-cube path, the allocation describes the faces.
       The advertised array range may extend beyond the six stored faces. */
    if (sampled_cube && (d.depth != 1 || d.layers != cube_faces || d.width != d.height || d.pow2_pad ||
                 d.base_array || d.last_array < cube_faces - 1 || d.base_level || d.last_level ||
                 d.tiling_index != 13 || format.metal != MTLPixelFormatRGBA8Unorm))
        return failed(error,size,"pixel cube requires one square tiled RGBA8 UNORM cube with a full base-level view"), nil;
    /* Bounded host policy: a window of one cube's faces is a flat 2D array.
       The third unsampled coordinate is relative to that window, independently of DA.
       Multi-cube packing and hardware base/view semantics are outside this policy. */
    const bool storage_cube = storage && d.type == RT_IMAGE_CUBE && d.data_format == 10 && d.num_format == 0 &&
        d.depth == 1 && d.layers == cube_faces && d.width == d.height && !d.pow2_pad &&
        d.base_array <= d.last_array && d.last_array < cube_faces && !d.base_level && !d.last_level &&
        d.tiling_index == 13 && d.pitch % 8 == 0;
    const bool cube = sampled_cube || storage_cube;
    const bool arrayed = d.type == RT_IMAGE_1D_ARRAY || d.type == RT_IMAGE_2D_ARRAY || cube;
    const bool volume = storage && d.type == RT_IMAGE_3D;
    const bool r8_projection = storage && storage_r8_projection(d);
    if (!one_d && d.type != RT_IMAGE_2D && !arrayed && !volume) {
        if (storage) return failed(error,size,"compute image type %u is outside 1D/2D arrays and the selected 3D volume profile",d.type), nil;
        return failed(error, size, "only 1D/2D %s images and their arrays are modeled",stage), nil;
    }
    constexpr uint32_t image_dimension_limit = 16384, image_layer_limit = 2048; /* Metal feature-table limits. */
    constexpr uint32_t volume_dimension_limit = 2048;
    if (volume && (!d.depth || d.width > volume_dimension_limit || d.height > volume_dimension_limit || d.depth > volume_dimension_limit))
        return failed(error,size,"compute volume dimensions exceed the 3D profile"), nil;
    if (volume && (d.base_array || d.last_array))
        return failed(error,size,"compute volume view requires zero array fields"), nil;
    const uint32_t height = one_d ? 1 : d.height;
    if (!d.width || !height || d.width > image_dimension_limit || height > image_dimension_limit ||
        !d.layers || d.layers > image_layer_limit || d.pitch < d.width || d.pitch % format.block)
        return failed(error, size, "%s image dimensions, layers or pitch exceed the Metal profile",stage), nil;
    unsigned max_levels = 1;
    for (uint32_t extent = std::max(d.width, height); extent > 1; extent >>= 1) ++max_levels;
    if (d.base_level > d.last_level || d.last_level >= max_levels ||
        (arrayed && !sampled_cube && (d.base_array > d.last_array || d.last_array >= d.layers)))
        return failed(error, size, "%s image mip or array view exceeds its allocation",stage), nil;
    if (format.block > 1 && !x->device.supportsBCTextureCompression)
        return failed(error, size, "Metal device does not support BC textures"), nil;
    MTLTextureSwizzleChannels swizzle{};
    MTLTextureSwizzle *channels[] = {&swizzle.red,&swizzle.green,&swizzle.blue,&swizzle.alpha};
    const MTLTextureSwizzle components[] = {MTLTextureSwizzleRed,MTLTextureSwizzleGreen,MTLTextureSwizzleBlue,MTLTextureSwizzleAlpha};
    uint32_t selected_components = 0;
    for (unsigned i = 0; i < 4; ++i) {
        const unsigned select = d.swizzle >> (3 * i) & 7;
        if (storage) {
            if (format.components == 4 && !volume) {
                if (select < 4 || (selected_components & (1u << (select - 4))))
                    return failed(error,size,"compute image swizzle must preserve its stored components or permute all four"), nil;
                selected_components |= 1u << (select - 4);
            } else if (!r8_projection && i < format.components && select != 4 + i)
                return failed(error,size,"compute image swizzle must preserve its stored components"), nil;
            /* The common translator maps storage channels; native views keep physical order. */
            *channels[i] = components[i];
        } else if (select == 0) *channels[i] = MTLTextureSwizzleZero;
        else if (select == 1) *channels[i] = MTLTextureSwizzleOne;
        else if (select >= 4 && select < 4 + format.components) *channels[i] = components[select - 4];
        else return failed(error, size, "pixel image component selector %u has no established component", select), nil;
    }
    rt_tiling_level levels[RT_TILING_MAX_LEVELS]{}; rt_volume_tiling volume_layout{}; char reason[256] = {};
    uint64_t span = 0;
    if (volume) {
        if (rt_volume_layout(d.tiling_index,format.bytes,d.pitch,d.width,d.height,d.depth,d.pow2_pad,
                             &volume_layout,reason,sizeof reason))
            return failed(error,size,"compute volume layout: %s",reason), nil;
        span = volume_layout.size_bytes;
    } else {
        if (rt_tiling_mip_chain(d.tiling_index,format.bytes,format.block,d.pow2_pad,d.pitch,height,d.width,height,
                               d.last_level + 1,d.layers,levels,reason,sizeof reason))
            return failed(error,size,"%s image layout: %s",stage,reason), nil;
        const auto &last = levels[d.last_level];
        span = last.offset + rt_tiling_size(&last.layout,d.layers);
    }
    if (d.address < x->guest_base || d.address - x->guest_base > x->size || span > x->size - (d.address - x->guest_base))
        return failed(error,size,"%s image is outside the GPU-visible pool",stage), nil;
    if (storage_layout && !volume) *storage_layout = levels[0].layout;
    if (storage_volume && volume) *storage_volume = volume_layout;
    MetalImage *entry = nullptr;
    /* At most GCN_MAX_IMAGES sequential lookups precede a draw/dispatch. Promoting
       every hit and insertion keeps all of that call's views newer than victims;
       repeated writable aliases must continue to share one native view. */
    static_assert(static_cast<unsigned>(MAX_IMAGES) >= static_cast<unsigned>(GCN_MAX_IMAGES));
    auto hit = std::find_if(x->images.begin(),x->images.end(),[&](const MetalImage &image) {
        return image.storage == storage && std::equal(image.words.begin(),image.words.end(),words);
    });
    if (hit != x->images.end()) {
        std::rotate(hit,hit + 1,x->images.end());
        entry = &x->images.back();
    }
    if (!entry) {
        MTLTextureDescriptor *descriptor = [MTLTextureDescriptor new];
        descriptor.textureType = volume ? MTLTextureType3D : arrayed ? MTLTextureType2DArray : MTLTextureType2D; /* 1D is lowered as 2D by SPIRV-Cross. */
        descriptor.pixelFormat = format.metal; descriptor.width = d.width; descriptor.height = height;
        descriptor.depth = volume ? d.depth : 1;
        descriptor.mipmapLevelCount = d.last_level + 1; descriptor.arrayLength = volume ? 1 : d.layers;
        descriptor.usage = MTLTextureUsageShaderRead | MTLTextureUsagePixelFormatView;
        if (storage) descriptor.usage |= MTLTextureUsageShaderWrite;
        descriptor.storageMode = MTLStorageModeShared;
        id<MTLTexture> texture = [x->device newTextureWithDescriptor:descriptor];
        if (!texture) return failed(error,size,"Metal image allocation failed"), nil;
        const uint32_t first = arrayed && !sampled_cube ? d.base_array : 0;
        const uint32_t slices = sampled_cube ? cube_faces : arrayed ? d.last_array - d.base_array + 1 : 1;
        id<MTLTexture> view = [texture newTextureViewWithPixelFormat:format.metal textureType:descriptor.textureType
            levels:NSMakeRange(d.base_level,d.last_level - d.base_level + 1) slices:NSMakeRange(first,slices) swizzle:swizzle];
        if (!view) return failed(error,size,"Metal image view allocation failed"), nil;
        MetalImage image; std::copy(words,words + RT_IMAGE_DESCRIPTOR_WORDS,image.words.begin());
        image.storage = storage; image.texture = texture; image.view = view;
        /* Keep the old cache intact if either replacement allocation failed. */
        if (x->images.size() == MAX_IMAGES) x->images.erase(x->images.begin());
        x->images.push_back(std::move(image)); entry = &x->images.back();
    }
    const auto *base = static_cast<const uint8_t *>(x->view) + d.address - x->guest_base;
    if (volume) {
        const size_t row_bytes = static_cast<size_t>(d.width) * format.bytes, image_bytes = row_bytes * d.height;
        x->image_rows.resize(image_bytes * d.depth);
        rt_volume_detile(&volume_layout,base,x->image_rows.data());
        [entry->texture replaceRegion:MTLRegionMake3D(0,0,0,d.width,d.height,d.depth) mipmapLevel:0 slice:0
            withBytes:x->image_rows.data() bytesPerRow:row_bytes bytesPerImage:image_bytes];
        return entry->view;
    }
    for (unsigned level = 0; level <= d.last_level; ++level) {
        const auto &layout = levels[level];
        const uint32_t width = std::max(1u,d.width >> level), rows = std::max(1u,height >> level);
        const size_t row_bytes = static_cast<size_t>(layout.columns) * format.bytes, slice_bytes = row_bytes * layout.rows;
        const size_t transfer_row_bytes = cube && rows == 1 ? 0 : row_bytes;
        x->image_rows.resize(slice_bytes * d.layers);
        rt_tiling_detile(&layout.layout,base + layout.offset,x->image_rows.data(),layout.columns,layout.rows,d.layers);
        for (uint32_t slice = 0; slice < d.layers; ++slice)
            [entry->texture replaceRegion:MTLRegionMake2D(0,0,width,rows) mipmapLevel:level slice:slice
                withBytes:x->image_rows.data() + slice * slice_bytes bytesPerRow:transfer_row_bytes bytesPerImage:0];
    }
    return entry->view;
}

static id<MTLSamplerState> sampler_for(rt_executor *x, const uint32_t words[4], bool &linear, char *error, size_t size)
{
    const unsigned magnify = words[2] >> 20 & 3, minify = words[2] >> 22 & 3;
    enum { clamp_fields = 0x1ff, ratio_shift = 9, ratio_mask = 7u << ratio_shift,
           anisotropy_tuning = (7u << 16) | (0x3fu << 21), anisotropic_bilinear = 3, max_ratio = 4 };
    const bool anisotropic = magnify == anisotropic_bilinear;
    if ((words[0] & ~(clamp_fields | ratio_mask | anisotropy_tuning)) || magnify != minify ||
        (magnify > 1 && !anisotropic))
        return failed(error,size,"sampler options exceed matched point, bilinear or anisotropic bilinear sampling"), nil;
    const unsigned ratio = (words[0] & ratio_mask) >> ratio_shift;
    if (anisotropic && (ratio > max_ratio || (words[0] & anisotropy_tuning)))
        return failed(error,size,"sampler anisotropy ratio or tuning is outside the Metal profile"), nil;
    const MTLSamplerAddressMode modes[] = {MTLSamplerAddressModeRepeat,MTLSamplerAddressModeMirrorRepeat,MTLSamplerAddressModeClampToEdge};
    MTLSamplerDescriptor *descriptor = [MTLSamplerDescriptor new];
    unsigned address[3];
    for (unsigned axis = 0; axis < 3; ++axis) {
        address[axis] = words[0] >> (3 * axis) & 7;
        if (address[axis] > 2) return failed(error,size,"sampler address mode is not wrap, mirror or clamp-to-edge"), nil;
    }
    linear |= magnify != 0;
    for (const auto &sampler : x->samplers)
        if (std::equal(sampler.words.begin(),sampler.words.end(),words)) return sampler.state;
    if (x->samplers.size() == MAX_SAMPLERS) return failed(error,size,"sampler cache is full"), nil;
    descriptor.sAddressMode = modes[address[0]]; descriptor.tAddressMode = modes[address[1]]; descriptor.rAddressMode = modes[address[2]];
    descriptor.minFilter = descriptor.magFilter = magnify ? MTLSamplerMinMagFilterLinear : MTLSamplerMinMagFilterNearest;
    descriptor.maxAnisotropy = anisotropic ? 1u << ratio : 1u;
    descriptor.mipFilter = MTLSamplerMipFilterNotMipmapped; descriptor.normalizedCoordinates = YES;
    descriptor.lodMinClamp = descriptor.lodMaxClamp = 0;
    id<MTLSamplerState> state = [x->device newSamplerStateWithDescriptor:descriptor];
    if (!state) return failed(error,size,"Metal sampler allocation failed"), nil;
    MetalSampler sampler; std::copy(words,words + 4,sampler.words.begin()); sampler.state = state;
    x->samplers.push_back(std::move(sampler)); return state;
}

static int pixel_resources(rt_executor *x, const MetalState &state, MetalPixelResources &out, char *error, size_t size)
{
    out.input_controls = state.pixel_inputs;
    MetalProgram program;
    if (program_view(x,state.pixel.code,false,program,error,size)) return -1;
    char reason[256] = {}; gcn_image_resource images[GCN_MAX_IMAGES]{};
    if (gcn_image_resources(program.words,program.dwords,images,GCN_MAX_IMAGES,&out.image_count,reason,sizeof reason) ||
        gcn_sampler_resources(program.words,program.dwords,out.samplers,GCN_MAX_SAMPLERS,&out.sampler_count,reason,sizeof reason))
        return failed(error,size,"pixel resources: %s",reason);
    bool linear = false;
    for (unsigned i = 0; i < out.sampler_count; ++i) {
        uint32_t words[4];
        if (descriptor_words(x,out.samplers[i],state.user[1],state.pixel.user_sgprs,state.user_set[1],"pixel",words,4,error,size)) return -1;
        out.nondefault_lod |= (words[1] & 0xfffu) != 0 || (words[2] & 0x3fffu) != 0 || (words[2] >> 26 & 3) == 3;
        if (!(out.states[i] = sampler_for(x,words,linear,error,size))) return -1;
    }
    for (unsigned i = 0; i < out.image_count; ++i) {
        if (images[i].access & GCN_IMAGE_WRITE) return failed(error,size,"pixel image stores are not modeled");
        uint32_t words[RT_IMAGE_DESCRIPTOR_WORDS];
        if (descriptor_words(x,images[i].origin,state.user[1],state.pixel.user_sgprs,state.user_set[1],"pixel",words,RT_IMAGE_DESCRIPTOR_WORDS,error,size)) return -1;
        rt_image_descriptor descriptor{}; rt_image_descriptor_decode(words,&descriptor);
        const auto *format = image_format(descriptor,error,size); if (!format) return -1;
        if ((images[i].access & GCN_IMAGE_SAMPLE) && descriptor.last_level > descriptor.base_level && out.nondefault_lod)
            return failed(error,size,"multi-level image_sample requires default LOD controls in this Metal profile");
        const bool float32 = descriptor.num_format == 7;
        if (linear && (images[i].access & GCN_IMAGE_SAMPLE) &&
            (format->type != GCN_IMAGE_FLOAT || (float32 && !x->device.supports32BitFloatFiltering)))
            return failed(error,size,"sampled image format does not support linear filtering on this Metal device");
        const bool cube = descriptor.type == RT_IMAGE_CUBE;
        out.images[i] = {images[i].origin,
            descriptor.type == RT_IMAGE_1D || descriptor.type == RT_IMAGE_1D_ARRAY ? GCN_IMAGE_1D : GCN_IMAGE_2D,
            descriptor.type == RT_IMAGE_1D_ARRAY || descriptor.type == RT_IMAGE_2D_ARRAY || cube,format->type,format->components,1,cube,
            descriptor.swizzle != DST_SEL_IDENTITY ? descriptor.swizzle : 0u, 0, 0}; /* DST_SEL: for the texel a load outside the image reads */
        if (!(out.textures[i] = image_for(x,words,descriptor,*format,false,nullptr,nullptr,error,size))) return -1;
    }
    return 0;
}

/* Ordinary numeric-quad shaders retain their existing profile. Wave-dependent fragments
   require the checked normalizer; its descriptor-read proof uses resources validated above. */
static bool fragment_control_needed(const uint32_t *words, size_t count)
{
    if (count < 5) throw std::runtime_error("fragment control has no SPIR-V header");
    std::set<uint32_t> literal_booleans;
    bool broadcast = false, multiple_cases = false;
    for (size_t at = 5; at < count;) {
        const size_t extent = words[at] >> 16;
        if (!extent || extent > count - at)
            throw std::runtime_error("fragment control has an invalid instruction extent");
        const auto opcode = static_cast<spv::Op>(words[at] & 0xffffu);
        if ((opcode == spv::OpConstantTrue || opcode == spv::OpConstantFalse) && extent == 3)
            literal_booleans.insert(words[at + 2]);
        broadcast |= opcode == spv::OpGroupNonUniformQuadBroadcast;
        multiple_cases |= opcode == spv::OpSwitch && extent > 5;
        at += extent;
    }
    for (size_t at = 5; at < count; at += words[at] >> 16) {
        const size_t extent = words[at] >> 16;
        const auto opcode = static_cast<spv::Op>(words[at] & 0xffffu);
        if (opcode >= spv::OpGroupNonUniformElect && opcode <= spv::OpGroupNonUniformQuadSwap &&
            opcode != spv::OpGroupNonUniformQuadBroadcast) {
            if (opcode != spv::OpGroupNonUniformAny || extent != 5 || !literal_booleans.count(words[at + 4]))
                return true;
        }
        uint32_t builtin = spv::BuiltInMax;
        if (opcode == spv::OpDecorate && extent >= 4 && words[at + 2] == spv::DecorationBuiltIn)
            builtin = words[at + 3];
        if (opcode == spv::OpMemberDecorate && extent >= 5 && words[at + 3] == spv::DecorationBuiltIn)
            builtin = words[at + 4];
        switch (builtin) {
        case spv::BuiltInSubgroupSize: case spv::BuiltInNumSubgroups: case spv::BuiltInSubgroupId:
        case spv::BuiltInSubgroupLocalInvocationId: case spv::BuiltInSubgroupEqMask:
        case spv::BuiltInSubgroupGeMask: case spv::BuiltInSubgroupGtMask:
        case spv::BuiltInSubgroupLeMask: case spv::BuiltInSubgroupLtMask: return true;
        default: break;
        }
    }
    return broadcast && multiple_cases;
}

/* Check current draw state before every cached function return as well as compilation.
   Only symbolic requirements are cached; no callback or borrowed user-data pointer escapes. */
static int check_fragment_reads(rt_executor *x, const std::vector<pb::MetalFragmentRead> &reads,
    const uint32_t *data, unsigned declared, uint32_t written, char *error, size_t size)
{
    for (const auto &read : reads)
        if (!pb::metal_fragment_read_in_pool(read, data, declared, written, x->guest_base,
            x->memory.gpuAddress, std::min<uint64_t>(x->size, x->memory.length)))
            return failed(error, size, "pixel removed physical read lacks current declared, written and aligned pool coverage");
    return 0;
}

/* Stage-specific interface controls are disjoint within each stage: VS output
   control, or PS input address with SPI_BARYC_CNTL.FRONT_FACE_ALL_BITS. */
static id<MTLFunction> shader_for(rt_executor *x, bool vertex, uint64_t code, unsigned user, unsigned interface_control,
                                 unsigned parameter_capacity, bool flip_y, const uint32_t *data, uint32_t written,
                                 const MetalPixelResources *pixel, uint32_t &user_read, char *error, size_t error_size,
                                 MetalRectangleShader *rectangle = nullptr, const MetalVertexInstancing &instancing = {},
                                 const MetalColorOutputs &color_outputs = {}, bool vertex_only = false)
{
    MetalProgram program, callee; uint32_t target_read = 0;
    if (program_view(x, code, false, program, error, error_size) ||
        (vertex && vertex_callee(x, program, user, data, written, callee, target_read, error, error_size))) return nil;
    for (const auto &shader : x->shaders)
        if (shader.code == code && shader.vertex == vertex && shader.user == user && shader.interface_control == interface_control && shader.flip_y == flip_y &&
            shader.color_outputs == color_outputs && shader.capture == (rectangle != nullptr) && shader.vertex_only == vertex_only &&
            shader.instancing == instancing &&
            shader.callee == callee.address && shader.program.size() == program.dwords &&
            std::equal(shader.program.begin(), shader.program.end(), program.words) && shader.fetch.size() == callee.dwords &&
            (!callee.dwords || std::equal(shader.fetch.begin(), shader.fetch.end(), callee.words)) && same_pixel_resources(shader,pixel)) {
            if (shader.required_parameters > parameter_capacity)
                return failed(error, error_size, "%s allocation is smaller than the shader interface", vertex ? "vertex parameter" : "pixel interpolant"), nil;
            if (check_fragment_reads(x, shader.removed_fragment_reads, data, user, written, error, error_size)) return nil;
            user_read = shader.user_read;
            if (rectangle) *rectangle = shader.rectangle;
            return shader.function;
        }
    if (x->shaders.size() + x->compute_pipelines.size() >= MAX_SHADERS) return failed(error, error_size, "shader cache is full"), nil;
    uint32_t *spirv = nullptr; size_t count = 0; char reason[256] = {};
    unsigned required_parameters = 0;
    int result;
    if (vertex) {
        gcn_vertex_layout layout{};
        layout.user_sgprs = user; layout.output_control = interface_control;
        layout.address_offset = x->address_offset; layout.error_address = x->stop.gpuAddress;
        layout.user_data_read = &user_read;
        layout.callee = callee.words; layout.callee_dwords = callee.dwords; layout.code_address = code;
        layout.instance_vgprs = instancing.vgprs;
        layout.step_rates[0] = instancing.step_rates[0]; layout.step_rates[1] = instancing.step_rates[1];
        layout.step_rates_set = instancing.step_rates_set;
        result = gcn_translate_vertex(program.words, program.dwords, &layout, &spirv, &count, reason, sizeof reason);
    } else {
        gcn_pixel_layout layout{};
        layout.user_sgprs = user; layout.push_constant_offset = USER_BYTES;
        /* The enabled face input immediately follows the perspective-center pair. */
        layout.front_face = (interface_control & FRONT_FACE_ENA) != 0;
        layout.front_face_all_bits = (interface_control & FRONT_FACE_ALL_BITS) != 0;
        layout.front_face_vgpr = PIXEL_BARYCENTRIC_VGPRS;
        layout.position_enable = (interface_control & POS_X_FLOAT_ENA ? GCN_PIXEL_POSITION_X : 0u) |
            (interface_control & POS_Y_FLOAT_ENA ? GCN_PIXEL_POSITION_Y : 0u);
        layout.position_vgpr = PIXEL_BARYCENTRIC_VGPRS;
        layout.address_offset = x->address_offset; layout.error_address = x->stop.gpuAddress;
        layout.user_data_read = &user_read;
        layout.images = pixel->images; layout.image_count = pixel->image_count;
        layout.samplers = pixel->samplers; layout.sampler_count = pixel->sampler_count;
        layout.input_controls = pixel->input_controls.data();
        layout.required_inputs = &required_parameters;
        result = gcn_translate_pixel(program.words, program.dwords, &layout, &spirv, &count, reason, sizeof reason);
    }
    if (result) return failed(error, error_size, "%s shader translation: %s", vertex ? "vertex" : "pixel", reason), nil;
    user_read |= target_read;
    std::unique_ptr<uint32_t, decltype(&std::free)> owned(spirv, &std::free);
    try {
        const bool controlled = !vertex && fragment_control_needed(spirv,count);
        const uint64_t fault_address = x->stop.gpuAddress + offsetof(MetalShaderStops, fragment_quad);
        std::unique_ptr<MetalCompiler> compiler_owner;
        std::vector<pb::MetalFragmentRead> removed_fragment_reads;
        if (controlled) {
            std::vector<pb::MetalDescriptorSpan> spans;
            const auto append = [&](const gcn_resource_origin &origin, unsigned words) {
                if (origin.from_memory)
                    spans.push_back({origin.pointer_sgpr,origin.offset,
                        words * static_cast<uint32_t>(sizeof(uint32_t)),true});
            };
            for (unsigned i = 0; i < pixel->image_count; ++i)
                append(pixel->images[i].origin,RT_IMAGE_DESCRIPTOR_WORDS);
            for (unsigned i = 0; i < pixel->sampler_count; ++i) append(pixel->samplers[i],4);
            /* pixel_resources already checked every span on this draw. Cache equality keeps
               these origins fixed, while subsequent draws revalidate their actual pointers. */
            const auto coverage = [&](const pb::MetalFragmentRead &read) {
                if (!pb::metal_fragment_read_in_pool(read, data, user, written, x->guest_base,
                    x->memory.gpuAddress, std::min<uint64_t>(x->size, x->memory.length)))
                    throw std::runtime_error("pixel removed physical read lacks current declared, written and aligned pool coverage");
                return true;
            };
            const auto prepared = pb::prepare_metal_fragment(spirv,count,spans,x->address_offset,USER_BYTES,coverage);
            removed_fragment_reads = prepared.dce.removed_reads;
            if (check_fragment_reads(x, removed_fragment_reads, data, user, written, error, error_size)) return nil;
            compiler_owner = std::make_unique<MetalCompiler>(prepared,fault_address);
        } else compiler_owner = std::make_unique<MetalCompiler>(spirv,count,fault_address);
        auto &compiler = *compiler_owner;
        auto options = compiler.get_msl_options();
        /* A nonrasterizing Metal vertex entry returns void. Keep guest buffer stores
           without the rectangle capture ABI or an unused stage-output buffer. */
        options.disable_rasterization = vertex_only;
        if (!vertex) options.enable_frag_output_mask = color_outputs.enabled;
        compiler.set_msl_options(options);
        /* Vertex quad operations remain outside their profile. Prepared pixel control has
           no native wave vote or dispatcher; its Boolean quad reads are checked separately. */
        for (size_t at = 5; at < count;) {
            const uint32_t words = spirv[at] >> 16, opcode = spirv[at] & 0xffffu;
            if (!words || words > count - at)
                return failed(error, error_size, "translated draw SPIR-V has an invalid instruction extent"), nil;
            if ((opcode == spv::OpGroupNonUniformQuadSwap && !controlled) ||
                (vertex && opcode == spv::OpGroupNonUniformQuadBroadcast))
                return failed(error, error_size, "whole-quad shader operations are outside the Metal draw profile"), nil;
            at += words;
        }
        const auto resources = compiler.get_shader_resources();
        const auto &parameters = vertex ? resources.stage_outputs : resources.stage_inputs;
        for (const auto &parameter : parameters) {
            if (compiler.has_decoration(parameter.id, spv::DecorationBuiltIn)) continue;
            const auto &type = compiler.get_type(parameter.type_id);
            if (!compiler.has_decoration(parameter.id, spv::DecorationLocation) || !type.array.empty() ||
                type.basetype != spirv_cross::SPIRType::Float || type.width != 32 || type.vecsize != 4 || type.columns != 1)
                return failed(error, error_size, "shader parameter interface is not a located float4"), nil;
            const unsigned location = compiler.get_decoration(parameter.id, spv::DecorationLocation);
            if (location >= PARAMETER_LIMIT) return failed(error, error_size, "shader parameter location exceeds the modeled range"), nil;
            if (vertex) required_parameters = std::max(required_parameters, location + 1);
        }
        if (required_parameters > parameter_capacity)
            return failed(error, error_size, "%s allocation is smaller than the shader interface", vertex ? "vertex parameter" : "pixel interpolant"), nil;
        if (!vertex) {
            unsigned translated_outputs = 0;
            for (const auto &color : resources.stage_outputs) {
                if (compiler.has_decoration(color.id, spv::DecorationBuiltIn)) continue;
                if (!compiler.has_decoration(color.id, spv::DecorationLocation))
                    return failed(error,error_size,"pixel color output has no location"), nil;
                const unsigned slot = compiler.get_decoration(color.id, spv::DecorationLocation);
                if (slot >= RT_COLOR_TARGETS || !(color_outputs.declared & (1u << slot)))
                    return failed(error,error_size,"pixel output slot %u has no declared color export",slot), nil;
                translated_outputs |= 1u << slot;
            }
            if (color_outputs.enabled & ~translated_outputs)
                return failed(error,error_size,"an enabled color attachment has no shader output"), nil;
        }
        id<MTLFunction> function = compile_msl(x, compiler,
            vertex ? spv::ExecutionModelVertex : spv::ExecutionModelFragment, flip_y, error, error_size, pixel, rectangle);
        if (!function) return nil;
        std::vector<uint32_t> fetch;
        if (callee.dwords) fetch.assign(callee.words, callee.words + callee.dwords);
        x->shaders.push_back({code, callee.address, user, interface_control, required_parameters, user_read, vertex, flip_y, color_outputs,
            rectangle != nullptr, vertex_only, rectangle ? *rectangle : MetalRectangleShader{}, instancing,
            std::vector<uint32_t>(program.words, program.words + program.dwords), std::move(fetch),
            pixel ? std::vector<gcn_image_binding>(pixel->images,pixel->images + pixel->image_count) : std::vector<gcn_image_binding>{},
            pixel ? std::vector<gcn_resource_origin>(pixel->samplers,pixel->samplers + pixel->sampler_count) : std::vector<gcn_resource_origin>{},
            pixel ? pixel->input_controls : MetalPixelInputs{}, std::move(removed_fragment_reads),function});
        return function;
    } catch (const std::exception &exception) { return failed(error, error_size, "SPIR-V to MSL: %s", exception.what()), nil; }
}

static id<MTLRenderPipelineState> pipeline_for(rt_executor *x, id<MTLFunction> vertex, id<MTLFunction> pixel,
                                             const MetalColorAttachments &colors, MTLPixelFormat depth_format,
                                             MTLPixelFormat stencil_format, char *error, size_t size, bool rasterize = true)
{
    for (const auto &entry : x->pipelines)
        if (entry.vertex == vertex && entry.pixel == pixel && entry.depth_format == depth_format &&
            entry.stencil_format == stencil_format && entry.rasterize == rasterize && entry.colors == colors)
            return entry.pipeline;
    if (x->pipelines.size() == MAX_PIPELINES) return failed(error, size, "draw pipeline cache is full"), nil;
    NSError *failure = nil;
    MTLRenderPipelineDescriptor *description = [MTLRenderPipelineDescriptor new];
    description.vertexFunction = vertex; description.fragmentFunction = pixel; description.rasterizationEnabled = rasterize;
    description.depthAttachmentPixelFormat = depth_format; description.stencilAttachmentPixelFormat = stencil_format;
    for (unsigned slot = 0; slot < colors.size(); ++slot) {
        const auto &color = colors[slot];
        if (color.format == MTLPixelFormatInvalid) continue;
        auto *attachment = description.colorAttachments[slot];
        attachment.pixelFormat = color.format;
        attachment.writeMask = color.write ? MTLColorWriteMaskAll : MTLColorWriteMaskNone;
        if (color.blend.enabled) {
            attachment.blendingEnabled = YES;
            attachment.rgbBlendOperation = MTLBlendOperationAdd; attachment.alphaBlendOperation = MTLBlendOperationAdd;
            attachment.sourceRGBBlendFactor = color.blend.source; attachment.destinationRGBBlendFactor = color.blend.destination;
            attachment.sourceAlphaBlendFactor = color.blend.alpha_source; attachment.destinationAlphaBlendFactor = color.blend.alpha_destination;
        }
    }
    id<MTLRenderPipelineState> pipeline = [x->device newRenderPipelineStateWithDescriptor:description error:&failure];
    if (!pipeline) return failed(error, size, "Metal draw pipeline: %s", failure.localizedDescription.UTF8String), nil;
    x->pipelines.push_back({vertex, pixel, depth_format, stencil_format, rasterize, colors, pipeline});
    return pipeline;
}

struct MetalIndices {
    MTLIndexType type;
    NSUInteger offset;
};

static int complete_commands(rt_executor *x, id<MTLCommandBuffer> command, char *error, size_t size)
{
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    if (!done) return failed(error, size, "Metal completion semaphore allocation failed");
    id<MTLBuffer> keep_pool = x->memory, keep_stop = x->stop;
    [command addCompletedHandler:^(id<MTLCommandBuffer> completed) {
        (void)completed;
        if (keep_pool.length && keep_stop.length) dispatch_semaphore_signal(done);
    }];
    [command commit];
    if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 30000ll * NSEC_PER_MSEC))) {
        x->failed = true; return failed(error, size, "Metal GPU completion timed out; destroy the executor");
    }
    if (command.status != MTLCommandBufferStatusCompleted || command.error) {
        x->failed = true; return failed(error, size, "Metal GPU submission failed: %s", command.error.localizedDescription.UTF8String);
    }
    return 0;
}

/* One native plane per guest aspect. Guest bytes remain authoritative between draws.
   Private textures use explicit aspect blits; combined D32/S8 never assumes a host packing. */
struct MetalDepthPlane {
    rt_depth_layout layout{};
    uint64_t address = 0;
    uint32_t slice = 0;
    bool write = false;
    NSUInteger row = 0;
    MTLBlitOption aspect = MTLBlitOptionNone;
    id<MTLTexture> texture = nil;
    id<MTLBuffer> staging = nil;
};
struct MetalDepthAttachments {
    MetalDepthPlane z, stencil;
    uint32_t width = 0, height = 0, reference[2] = {};
    uint64_t htile_address = 0, htile_span = 0;
    float clear_depth = 0;
    bool clear = false;
    id<MTLDepthStencilState> state = nil;
};
enum { DEPTH_GEOMETRY, DEPTH_Z, DEPTH_STENCIL, DEPTH_Z_READ, DEPTH_STENCIL_READ,
       DEPTH_Z_WRITE, DEPTH_STENCIL_WRITE, DEPTH_SIZE, DEPTH_SLICE };
static bool depth_word_set(const MetalState &s, unsigned index) { return (s.depth_written & (1u << index)) != 0; }
static bool pool_range(const rt_executor *x, uint64_t address, uint64_t span)
{
    return address >= x->guest_base && address - x->guest_base <= x->size && span <= x->size - (address - x->guest_base);
}
static bool overlap(uint64_t a, uint64_t as, uint64_t b, uint64_t bs) { return a < b + bs && b < a + as; }
static MTLCompareFunction depth_compare(unsigned function)
{
    static const MTLCompareFunction functions[] = {MTLCompareFunctionNever, MTLCompareFunctionLess, MTLCompareFunctionEqual,
        MTLCompareFunctionLessEqual, MTLCompareFunctionGreater, MTLCompareFunctionNotEqual, MTLCompareFunctionGreaterEqual,
        MTLCompareFunctionAlways};
    return functions[function];
}
static int depth_plane(rt_executor *x, const MetalState &s, bool stencil, bool write, MetalDepthPlane &p, char *error, size_t size)
{
    const unsigned read_index = stencil ? DEPTH_STENCIL_READ : DEPTH_Z_READ;
    const unsigned write_index = stencil ? DEPTH_STENCIL_WRITE : DEPTH_Z_WRITE;
    if (!depth_word_set(s,read_index) || (write && !depth_word_set(s,write_index)))
        return failed(error,size,"%s plane requires its read and active write base",stencil ? "stencil" : "depth");
    p.address = static_cast<uint64_t>(s.depth_words[read_index]) << 8;
    if (write && s.depth_words[read_index] != s.depth_words[write_index])
        return failed(error,size,"distinct depth/stencil read and write bases are not modeled");
    p.slice = s.depth_view & 0x7ffu; p.write = write;
    if (rt_tiling_depth_layout(s.depth_words[DEPTH_GEOMETRY],s.depth_words[DEPTH_Z],s.depth_words[DEPTH_STENCIL],
        s.depth_words[DEPTH_SIZE],s.depth_words[DEPTH_SLICE],stencil ? RT_DEPTH_ASPECT_STENCIL : RT_DEPTH_ASPECT_Z,
        &p.layout,error,size)) return -1;
    if (!pool_range(x,p.address,rt_tiling_size(&p.layout.tiles,p.slice + 1)))
        return failed(error,size,"%s plane is outside the GPU-visible pool",stencil ? "stencil" : "depth");
    p.row = (static_cast<NSUInteger>(p.layout.width) * p.layout.tiles.element_bytes + 255) & ~NSUInteger(255);
    p.staging = [x->device newBufferWithLength:p.row * p.layout.height options:MTLResourceStorageModeShared];
    if (!p.staging) return failed(error,size,"depth/stencil staging allocation failed");
    return 0;
}
static id<MTLTexture> depth_texture(rt_executor *x, MTLPixelFormat format, uint32_t width, uint32_t height)
{
    auto descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format width:width height:height mipmapped:NO];
    descriptor.storageMode = MTLStorageModePrivate; descriptor.usage = MTLTextureUsageRenderTarget;
    return [x->device newTextureWithDescriptor:descriptor];
}
enum { TILE_SURFACE_ENABLE = 1u << 29, ALLOW_EXPCLEAR = 1u << 27,
    TILE_STENCIL_DISABLE = 1u << 29, HTILE_PRELOAD = 1u << 3, HTILE_ZMASK = 0xf };

/* Metal never keeps compressed depth in guest memory. A uniform clear tag
   supplies the entire plane; expanded tiles already have authoritative bytes. */
static int depth_htile(rt_executor *x, const MetalState &s, MetalDepthAttachments &d, char *error, size_t size)
{
    if (d.z.layout.tiles.element_bytes != sizeof(float) || d.z.layout.tiles.kind != RT_TILING_2D || d.z.slice ||
        (s.htile_surface & ~HTILE_PRELOAD) ||
        ((s.depth_words[DEPTH_STENCIL] & 1u) && !(s.depth_words[DEPTH_STENCIL] & TILE_STENCIL_DISABLE)))
        return failed(error,size,"HTILE requires tiled single-slice D32 without stencil metadata");
    if (!s.htile_base_set) return failed(error,size,"HTILE requires an explicit base register");
    d.htile_address = static_cast<uint64_t>(s.htile_base) << 8;
    d.htile_span = rt_tiling_htile_size(d.width,d.height);
    if (d.htile_address % 2048 || !pool_range(x,d.htile_address,d.htile_span))
        return failed(error,size,"HTILE base is unaligned or outside the GPU-visible pool");
    for (const auto *p : {&d.z,&d.stencil})
        if (p->staging && overlap(d.htile_address,d.htile_span,p->address,rt_tiling_size(&p->layout.tiles,p->slice + 1)))
            return failed(error,size,"HTILE overlaps a depth or stencil plane");
    const auto *data = static_cast<const uint8_t *>(x->view) + d.htile_address - x->guest_base;
    unsigned cleared = 0, expanded = 0;
    for (uint32_t y = 0; y < d.height; y += 8) for (uint32_t col = 0; col < d.width; col += 8) {
        uint32_t word;
        std::memcpy(&word,data + rt_tiling_htile_offset(d.width,col,y),sizeof word);
        switch (word & HTILE_ZMASK) {
        case 0: ++cleared; break;
        case HTILE_ZMASK: ++expanded; break;
        default: return failed(error,size,"compressed HTILE depth tiles are not modeled");
        }
    }
    if (!cleared) return 0;
    if (expanded) return failed(error,size,"partly fast-cleared HTILE is not modeled");
    if (!s.depth_clear_set) return failed(error,size,"HTILE depth clear requires DB_DEPTH_CLEAR");
    std::memcpy(&d.clear_depth,&s.depth_clear,sizeof d.clear_depth);
    if (!std::isfinite(d.clear_depth) || d.clear_depth < 0 || d.clear_depth > 1)
        return failed(error,size,"HTILE depth clear value is outside the finite 0..1 range");
    d.clear = true;
    d.z.write = true; /* Publish the resolved plane even for draws with depth writes disabled. */
    return 0;
}

static void expand_depth_htile(rt_executor *x, const MetalDepthAttachments &d)
{
    if (!d.clear) return;
    auto *data = static_cast<uint8_t *>(x->view) + d.htile_address - x->guest_base;
    for (uint32_t y = 0; y < d.height; y += 8) for (uint32_t col = 0; col < d.width; col += 8)
        data[rt_tiling_htile_offset(d.width,col,y)] |= HTILE_ZMASK;
}

/* AMD GFX7 compare/stencil encodings. Clear, copy and resummarize commands
   stop before attachment work; full HTILE clears use the metadata path. */
static int depth_attachments(rt_executor *x, const MetalState &s, MetalDepthAttachments &d, char *error, size_t size)
{
    const uint32_t control = s.depth_set ? s.depth : 0;
    if (s.render_control & ~0x60u) return failed(error,size,"DB_RENDER_CONTROL clears, copies or resummarize are not modeled");
    if (control & ~0x007007ffu) return failed(error,size,"unmodeled DB_DEPTH_CONTROL fields");
    if (!(control & (Z_ENABLE | STENCIL_ENABLE | 8u))) return 0; /* Z_WRITE alone does not enable a test. */
    if (!depth_word_set(s,DEPTH_Z) || !depth_word_set(s,DEPTH_STENCIL))
        return failed(error,size,"depth or stencil testing requires an explicit depth target format");
    const bool z_buffer = (s.depth_words[DEPTH_Z] & 3u) != 0;
    if (z_buffer && (control & 8u)) return failed(error,size,"depth bounds testing is not modeled");
    const bool z = (control & Z_ENABLE) && z_buffer;
    const bool stencil = (control & STENCIL_ENABLE) && (s.depth_words[DEPTH_STENCIL] & 1u);
    if (!z && !stencil) return 0; /* Explicitly disabled formats disable their tests. */
    if (!s.depth_view_set || !depth_word_set(s,DEPTH_GEOMETRY) || !depth_word_set(s,DEPTH_SIZE) || !depth_word_set(s,DEPTH_SLICE))
        return failed(error,size,"depth target requires geometry, extent, stride and view registers");
    if ((s.depth_view & ~0x03ffe7ffu) || (s.depth_view & 0x7ffu) != (s.depth_view >> 13 & 0x7ffu))
        return failed(error,size,"depth view must select exactly one slice with modeled view fields");
    if ((s.depth_words[DEPTH_GEOMETRY] & ~0x001fffffu) || (s.depth_words[DEPTH_Z] & ~0xb870e00fu) ||
        (s.depth_words[DEPTH_STENCIL] & ~0x2870e001u) || (s.depth_words[DEPTH_SIZE] & ~0x003fffffu) ||
        (s.depth_words[DEPTH_SLICE] & ~0x003fffffu)) return failed(error,size,"unmodeled depth surface fields");
    const uint32_t width = ((s.depth_words[DEPTH_SIZE] & 0x7ffu) + 1) * 8;
    const uint32_t height = ((s.depth_words[DEPTH_SIZE] >> 11 & 0x7ffu) + 1) * 8;
    if (width > MAX_DIMENSION || height > MAX_DIMENSION) return failed(error,size,"depth target dimensions exceed 4096");
    const uint32_t z_info = s.depth_words[DEPTH_Z], stencil_info = s.depth_words[DEPTH_STENCIL];
    const bool stencil_without_metadata = !z && stencil && (stencil_info & TILE_STENCIL_DISABLE);
    const bool htile = (z_info & TILE_SURFACE_ENABLE) != 0;
    if (!stencil_without_metadata && ((z_info & ALLOW_EXPCLEAR) || (!z && htile)))
        return failed(error,size,"HTILE or expanded depth clears are not modeled");
    if (stencil && (stencil_info & ALLOW_EXPCLEAR))
        return failed(error,size,"expanded stencil clears are not modeled");
    /* GFX7 RowSize encodings have a 1KiB minimum. Larger splits require an explicit
       GB_ADDR_CONFIG profile, which this executor does not model. Split7 stays undefined. */
    if ((s.depth_words[DEPTH_GEOMETRY] >> 4 & 15u) == 4) {
        for (unsigned plane = 0; plane < 2; ++plane) {
            if (!(plane ? stencil : z)) continue;
            const unsigned split = s.depth_words[plane ? DEPTH_STENCIL : DEPTH_Z] >> 13 & 7u;
            if (split == 5 || split == 6) return failed(error,size,"depth tile splits above 1024 bytes require a DRAM row profile");
        }
    }
    auto description = [MTLDepthStencilDescriptor new];
    description.depthCompareFunction = z ? depth_compare(control >> 4 & 7u) : MTLCompareFunctionAlways;
    const bool z_write = z && (control & Z_WRITE_ENABLE) && !(s.depth_view & (1u << 24));
    description.depthWriteEnabled = z_write;
    bool stencil_write = false;
    if (stencil) {
        if (!s.stencil_control_set) return failed(error,size,"stencil test requires DB_STENCIL_CONTROL");
        if (s.stencil_control & 0xff000000u) return failed(error,size,"unmodeled DB_STENCIL_CONTROL fields");
        static const MTLStencilOperation operations[] = {MTLStencilOperationKeep,MTLStencilOperationZero,MTLStencilOperationKeep,
            MTLStencilOperationReplace,MTLStencilOperationReplace,MTLStencilOperationIncrementClamp,MTLStencilOperationDecrementClamp,
            MTLStencilOperationInvert,MTLStencilOperationIncrementWrap,MTLStencilOperationDecrementWrap};
        for (unsigned face = 0; face < 2; ++face) {
            const unsigned source = face && (control & 0x80u) ? 1 : 0;
            if (!s.stencil_reference_set[source]) return failed(error,size,"stencil test requires its front/back reference mask");
            const uint32_t reference = s.stencil_reference[source], ops = s.stencil_control >> (source * 12) & 0xfffu;
            const unsigned compare = control >> (source ? 20 : 8) & 7u, op_value = reference >> 24, test_value = reference & 255u;
            bool replace_test = false, replace_op = false, changes = false;
            for (unsigned k = 0; k < 3; ++k) {
                const unsigned op = ops >> (4 * k) & 15u;
                if (op >= 10 || op == 2) return failed(error,size,"stencil operation %u is not modeled",op);
                if ((op == 5 || op == 6 || op == 8 || op == 9) && op_value != 1)
                    return failed(error,size,"stencil arithmetic requires STENCILOPVAL 1");
                replace_test |= op == 3; replace_op |= op == 4; changes |= op != 0;
            }
            if (replace_op && op_value != test_value && (replace_test || (compare != 0 && compare != 7)))
                return failed(error,size,"stencil replace operation value conflicts with its test reference");
            auto f = [MTLStencilDescriptor new]; f.stencilCompareFunction = depth_compare(compare);
            f.stencilFailureOperation = operations[ops & 15u];
            f.depthStencilPassOperation = operations[ops >> 4 & 15u];
            f.depthFailureOperation = operations[ops >> 8 & 15u];
            f.readMask = reference >> 8 & 255u; f.writeMask = s.depth_view & (1u << 25) ? 0 : reference >> 16 & 255u;
            stencil_write |= changes && f.writeMask != 0;
            d.reference[face] = replace_op ? op_value : test_value;
            if (face) description.backFaceStencil = f; else description.frontFaceStencil = f;
        }
    }
    if (z && depth_plane(x,s,false,z_write,d.z,error,size)) return -1;
    if (stencil && depth_plane(x,s,true,stencil_write,d.stencil,error,size)) return -1;
    d.width = width; d.height = height;
    if (z && htile && depth_htile(x,s,d,error,size)) return -1;
    const bool combined = z && stencil && (s.depth_words[DEPTH_Z] & 3u) == 3;
    if (z && stencil && !combined && ![x->device supportsFamily:MTLGPUFamilyApple2])
        return failed(error,size,"separate D16/S8 attachments require Apple GPU family 2");
    if (z) d.z.texture = depth_texture(x,combined ? MTLPixelFormatDepth32Float_Stencil8 :
        ((s.depth_words[DEPTH_Z] & 3u) == 1 ? MTLPixelFormatDepth16Unorm : MTLPixelFormatDepth32Float),width,height);
    if (stencil) d.stencil.texture = combined ? d.z.texture : depth_texture(x,MTLPixelFormatStencil8,width,height);
    if ((z && !d.z.texture) || (stencil && !d.stencil.texture)) return failed(error,size,"depth/stencil texture allocation failed");
    if (combined) { d.z.aspect = MTLBlitOptionDepthFromDepthStencil; d.stencil.aspect = MTLBlitOptionStencilFromDepthStencil; }
    d.state = [x->device newDepthStencilStateWithDescriptor:description];
    if (!d.state) return failed(error,size,"depth/stencil state allocation failed");
    if (z && stencil && overlap(d.z.address,rt_tiling_size(&d.z.layout.tiles,d.z.slice + 1),
        d.stencil.address,rt_tiling_size(&d.stencil.layout.tiles,d.stencil.slice + 1)))
        return failed(error,size,"overlapping depth and stencil planes are not modeled");
    return 0;
}
static void load_depth_plane(rt_executor *x, const MetalDepthPlane &p, const float *clear = nullptr)
{
    if (!p.texture) return;
    auto *rows = static_cast<uint8_t *>(p.staging.contents);
    if (clear) {
        /* Initialize even the depth texels outside the smaller render area. */
        for (uint32_t y = 0; y < p.layout.height; ++y)
            std::fill_n(reinterpret_cast<float *>(rows + y * p.row),p.layout.width,*clear);
        return;
    }
    const auto *guest = static_cast<const uint8_t *>(x->view) + p.address - x->guest_base;
    const auto &t = p.layout.tiles;
    for (uint32_t y = 0; y < p.layout.height; ++y) for (uint32_t col = 0; col < p.layout.width; ++col)
        std::memcpy(rows + y * p.row + col * t.element_bytes,guest + rt_tiling_offset(&t,col,y,p.slice),t.element_bytes);
}
static void copy_depth_plane(id<MTLBlitCommandEncoder> blit, const MetalDepthPlane &p, bool upload)
{
    if (!p.texture || (!upload && !p.write)) return;
    const auto extent = MTLSizeMake(p.layout.width,p.layout.height,1);
    if (upload) [blit copyFromBuffer:p.staging sourceOffset:0 sourceBytesPerRow:p.row sourceBytesPerImage:p.row * p.layout.height
        sourceSize:extent toTexture:p.texture destinationSlice:0 destinationLevel:0 destinationOrigin:MTLOriginMake(0,0,0) options:p.aspect];
    else [blit copyFromTexture:p.texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0) sourceSize:extent
        toBuffer:p.staging destinationOffset:0 destinationBytesPerRow:p.row destinationBytesPerImage:p.row * p.layout.height options:p.aspect];
}
static void store_depth_plane(rt_executor *x, const MetalDepthPlane &p)
{
    if (!p.texture || !p.write) return; /* Read-only planes are never converted or published back. */
    auto *guest = static_cast<uint8_t *>(x->view) + p.address - x->guest_base;
    const auto *rows = static_cast<const uint8_t *>(p.staging.contents); const auto &t = p.layout.tiles;
    for (uint32_t y = 0; y < p.layout.height; ++y) for (uint32_t col = 0; col < p.layout.width; ++col)
        std::memcpy(guest + rt_tiling_offset(&t,col,y,p.slice),rows + y * p.row + col * t.element_bytes,t.element_bytes);
}

static int fragment_quad_runtime_stop(rt_executor *x, char *error, size_t size)
{
    const auto *stops = static_cast<const volatile MetalShaderStops *>(x->stop.contents);
    if (!stops->fragment_quad) return 0;
    /* Other fragments may already have written buffers. Fail terminally before publishing
       target/depth readbacks; this is a post-execution failure, not a rollback. */
    x->failed = true;
    return failed(error, size, "shader runtime stop: fragment quad source invocation is inactive");
}

static int shader_runtime_stop(rt_executor *x, char *error, size_t size)
{
    const uint32_t stop = *static_cast<volatile uint32_t *>(x->stop.contents);
    *static_cast<volatile uint32_t *>(x->stop.contents) = 0;
    if (stop >> GCN_RUNTIME_STOP_KIND_SHIFT == GCN_RUNTIME_STOP_BUFFER_FORMAT)
        return failed(error, size, "shader runtime stop: %u-component buffer %s, DATA_FORMAT %u, NUM_FORMAT %u%s is unsupported",
            stop & 7, stop & 0x80 ? "store" : "load", stop >> 8 & 15, stop >> 4 & 7, stop & 8 ? ", nonidentity swizzle" : "");
    if (stop >> GCN_RUNTIME_STOP_KIND_SHIFT == GCN_RUNTIME_STOP_VCC_UNKNOWN)
        return failed(error, size, "shader runtime stop: VCC lane mask is unknown after a scalar half write");
    if (stop >> GCN_RUNTIME_STOP_KIND_SHIFT == GCN_RUNTIME_STOP_WAVE_PC)
        return failed(error, size, "shader runtime stop: logical wave invocations disagree on the program counter");
    if (stop) return failed(error, size, "shader runtime stop with unknown code %#x", stop);
    return 0;
}

/* Capabilities include subgroup votes even for programs that never use them. Inspect
   actual instructions: native simd_any cannot reconstruct inactive GCN mask bits. */
static int check_compute_subgroups(const uint32_t *spirv, size_t count, char *error, size_t size)
{
    if (count < 5 || spirv[0] != spv::MagicNumber)
        return failed(error, size, "invalid translated compute module");
    for (size_t at = 5; at < count;) {
        const uint32_t words = spirv[at] >> 16, opcode = spirv[at] & 0xffff;
        if (!words || words > count - at) return failed(error, size, "invalid translated compute instruction");
        if (opcode >= spv::OpGroupNonUniformElect && opcode <= spv::OpGroupNonUniformQuadSwap)
            return failed(error, size, "wave-wide compute operations require a complete 64-thread wave and supported operations (opcode %u)", opcode);
        at += words;
    }
    return 0;
}

/* Native read_write textures have a narrower format set than separate read/write accesses. */
static int storage_read_write(rt_executor *x, MTLPixelFormat format, char *error, size_t size)
{
    MTLReadWriteTextureTier required = MTLReadWriteTextureTier2;
    switch (format) {
    case MTLPixelFormatR32Float: case MTLPixelFormatR32Uint: case MTLPixelFormatR32Sint:
        required = MTLReadWriteTextureTier1; break;
    case MTLPixelFormatR8Unorm: case MTLPixelFormatRGBA8Unorm: case MTLPixelFormatRGBA8Uint: case MTLPixelFormatRGBA32Float:
        break;
    default: return failed(error,size,"this compute image format has no native read_write texture support");
    }
    return x->device.readWriteTextureSupport >= required ? 0 : failed(error,size,"Metal device lacks the required read_write texture tier");
}

static int compute_resources(rt_executor *x, const rt_compute_shader &shader, const uint32_t *code, size_t dwords,
                             const uint32_t *user, uint32_t written, MetalComputeResources &out, char *error, size_t size)
{
    char reason[256] = {}; gcn_image_resource images[GCN_MAX_IMAGES]{};
    if (gcn_image_resources(code,dwords,images,GCN_MAX_IMAGES,&out.image_count,reason,sizeof reason))
        return failed(error,size,"compute resources: %s",reason);
    for (unsigned i = 0; i < out.image_count; ++i) {
        if (images[i].access & GCN_IMAGE_SAMPLE) return failed(error,size,"compute image sampling is not modeled");
        uint32_t words[RT_IMAGE_DESCRIPTOR_WORDS];
        if (descriptor_words(x,images[i].origin,user,shader.user_sgprs,written,"compute",words,RT_IMAGE_DESCRIPTOR_WORDS,error,size)) return -1;
        auto &d = out.descriptors[i]; rt_image_descriptor_decode(words,&d);
        /* Match the Vulkan backend's explicit write-only sRGB compatibility policy:
           native RGBA8 storage is UNORM. GFX7 does not establish sRGB image stores. */
        const bool storage_1d2d = d.type == RT_IMAGE_1D || d.type == RT_IMAGE_2D ||
            d.type == RT_IMAGE_1D_ARRAY || d.type == RT_IMAGE_2D_ARRAY;
        if (storage_1d2d && images[i].access == GCN_IMAGE_WRITE && d.data_format == 10 && d.num_format == 9)
            d.num_format = 0;
        const auto *format = image_format(d,error,size); if (!format) return -1;
        if (format->block != 1 || d.num_format == 9)
            return failed(error,size,"compressed and sRGB compute storage images are not modeled");
        if (d.base_level || d.last_level) return failed(error,size,"compute storage images require relative and physical mip zero");
        if ((images[i].access & (GCN_IMAGE_READ | GCN_IMAGE_WRITE)) == (GCN_IMAGE_READ | GCN_IMAGE_WRITE) &&
            storage_read_write(x,format->metal,error,size)) return -1;
        if (d.type == RT_IMAGE_CUBE && images[i].access != GCN_IMAGE_WRITE)
            return failed(error,size,"compute cube storage requires write-only access");
        out.images[i] = {images[i].origin,
            d.type == RT_IMAGE_1D || d.type == RT_IMAGE_1D_ARRAY ? GCN_IMAGE_1D : d.type == RT_IMAGE_3D ? GCN_IMAGE_3D : GCN_IMAGE_2D,
            d.type == RT_IMAGE_1D_ARRAY || d.type == RT_IMAGE_2D_ARRAY || d.type == RT_IMAGE_CUBE,format->type,format->components,0,0,
            ((format->components == 4 && d.type != RT_IMAGE_3D) || storage_r8_projection(d)) ? d.swizzle : 0,0,0};
        out.access[i] = images[i].access;
        if (!(out.textures[i] = image_for(x,words,d,*format,true,&out.layouts[i],&out.volumes[i],error,size))) return -1;
        for (unsigned j = 0; j < i; ++j) {
            const auto &other = out.descriptors[j];
            if (((out.access[i] | out.access[j]) & GCN_IMAGE_WRITE) && out.textures[i] != out.textures[j] &&
                d.address < other.address + (other.type == RT_IMAGE_3D ? out.volumes[j].size_bytes : rt_tiling_size(&out.layouts[j],other.layers)) &&
                other.address < d.address + (d.type == RT_IMAGE_3D ? out.volumes[i].size_bytes : rt_tiling_size(&out.layouts[i],d.layers)))
                return failed(error,size,"overlapping compute images require the same native view");
        }
    }
    return 0;
}

/* Publish the exposed array slices or visible volume, preserving allocation padding. */
static void store_compute_image(rt_executor *x, const MetalComputeResources &resources, unsigned i)
{
    const auto &d = resources.descriptors[i]; const auto &layout = resources.layouts[i];
    if (d.type == RT_IMAGE_3D) {
        const auto &volume = resources.volumes[i];
        const size_t row_bytes = static_cast<size_t>(d.width) * volume.element_bytes, image_bytes = row_bytes * d.height;
        x->image_rows.resize(image_bytes * d.depth);
        [resources.textures[i] getBytes:x->image_rows.data() bytesPerRow:row_bytes bytesPerImage:image_bytes
            fromRegion:MTLRegionMake3D(0,0,0,d.width,d.height,d.depth) mipmapLevel:0 slice:0];
        auto *backing = static_cast<uint8_t *>(x->view) + d.address - x->guest_base;
        rt_volume_tile(&volume,x->image_rows.data(),backing);
        return;
    }
    const bool one_d = d.type == RT_IMAGE_1D || d.type == RT_IMAGE_1D_ARRAY;
    const bool arrayed = d.type == RT_IMAGE_1D_ARRAY || d.type == RT_IMAGE_2D_ARRAY || d.type == RT_IMAGE_CUBE;
    const uint32_t height = one_d ? 1 : d.height, first = arrayed ? d.base_array : 0, last = arrayed ? d.last_array : 0;
    const size_t row_bytes = static_cast<size_t>(d.width) * layout.element_bytes, slice_bytes = row_bytes * height;
    const size_t transfer_row_bytes = d.type == RT_IMAGE_CUBE && height == 1 ? 0 : row_bytes;
    x->image_rows.resize(slice_bytes * d.layers);
    auto *backing = static_cast<uint8_t *>(x->view) + d.address - x->guest_base;
    rt_tiling_detile(&layout,backing,x->image_rows.data(),d.width,height,d.layers);
    for (uint32_t slice = first; slice <= last; ++slice)
        [resources.textures[i] getBytes:x->image_rows.data() + slice * slice_bytes bytesPerRow:transfer_row_bytes bytesPerImage:0
            fromRegion:MTLRegionMake2D(0,0,d.width,height) mipmapLevel:0 slice:slice - first];
    rt_tiling_tile(&layout,x->image_rows.data(),backing,d.width,height,d.layers);
}

static id<MTLComputePipelineState> compute_pipeline_for(rt_executor *x, const rt_compute_shader &shader,
                                                       const uint32_t *user, uint32_t written, MetalComputeResources &resources,
                                                       uint32_t &user_read, char *error, size_t size)
{
    if (shader.code < x->guest_base || shader.code - x->guest_base >= x->size || shader.code % sizeof(uint32_t))
        return failed(error, size, "compute shader code is outside the GPU-visible pool or unaligned"), nil;
    const auto *code = reinterpret_cast<const uint32_t *>(static_cast<const uint8_t *>(x->view) + shader.code - x->guest_base);
    const size_t available = static_cast<size_t>((x->size - (shader.code - x->guest_base)) / sizeof(uint32_t));
    const long length = gcn_program_dwords(code, available);
    if (length <= 0) return failed(error, size, "compute shader has no complete GFX7 program"), nil;
    const size_t dwords = static_cast<size_t>(length);
    const bool workgroup_x = (shader.workgroup_id_enables & 1u) != 0;
    if (compute_resources(x,shader,code,dwords,user,written,resources,error,size)) return nil;
    for (const auto &entry : x->compute_pipelines)
        if (entry.code == shader.code && entry.user == shader.user_sgprs && entry.thread_id_components == shader.thread_id_components &&
            entry.workgroup_x == workgroup_x &&
            std::equal(entry.local_size, entry.local_size + 3, shader.threads) &&
            entry.program.size() == dwords && std::equal(entry.program.begin(), entry.program.end(), code) &&
            same_images(entry.images,resources.images,resources.image_count)) {
            user_read = entry.user_read;
            return entry.pipeline;
        }
    if (x->shaders.size() + x->compute_pipelines.size() >= MAX_SHADERS)
        return failed(error, size, "shader cache is full"), nil;
    gcn_compute_layout layout{};
    std::copy(shader.threads, shader.threads + 3, layout.local_size);
    layout.user_sgprs = shader.user_sgprs;
    layout.thread_id_vgprs = shader.thread_id_components + 1;
    layout.workgroup_wave_votes = static_cast<uint64_t>(shader.threads[0]) * shader.threads[1] * shader.threads[2] == GCN_WAVE_LANES;
    layout.workgroup_id_enables = workgroup_x ? 1u : 0u;
    layout.address_offset = x->address_offset;
    layout.error_address = x->stop.gpuAddress;
    layout.user_data_read = &user_read;
    layout.images = resources.images; layout.image_count = resources.image_count;
    uint32_t *spirv = nullptr; size_t count = 0; char reason[256] = {};
    if (gcn_translate_compute(code, dwords, &layout, &spirv, &count, reason, sizeof reason))
        return failed(error, size, "compute shader translation: %s", reason), nil;
    std::unique_ptr<uint32_t, decltype(&std::free)> owned(spirv, &std::free);
    if (check_compute_subgroups(spirv, count, error, size)) return nil;
    MetalCompiler compiler(spirv, count);
    id<MTLFunction> function = compile_msl(x, compiler, spv::ExecutionModelGLCompute, false, error, size, &resources);
    if (!function) return nil;
    NSError *failure = nil;
    id<MTLComputePipelineState> pipeline = [x->device newComputePipelineStateWithFunction:function error:&failure];
    if (!pipeline) return failed(error, size, "Metal compute pipeline: %s", failure.localizedDescription.UTF8String), nil;
    MetalComputePipeline entry{shader.code, {shader.threads[0], shader.threads[1], shader.threads[2]},
        shader.user_sgprs, shader.thread_id_components, workgroup_x, user_read, std::vector<uint32_t>(code,code + dwords),
        std::vector<gcn_image_binding>(resources.images,resources.images + resources.image_count),pipeline};
    x->compute_pipelines.push_back(std::move(entry));
    return pipeline;
}

/* Earlier draws have published their completed texels into the shared guest pool. */
static int dispatch_compute(rt_executor *x, const MetalState &state, const uint32_t groups[3], char *error, size_t size)
{
    if (!state.compute_set) return failed(error, size, "a dispatch requires a compute shader");
    const auto &shader = state.compute;
    if (shader.user_sgprs > GCN_USER_SGPR_MAX || shader.sgprs < shader.user_sgprs + (shader.workgroup_id_enables & 1u))
        return failed(error, size, "compute user SGPR count exceeds its modeled or declared allocation");
    if (shader.thread_id_components > THREAD_ID_XYZ)
        return failed(error, size, "undefined compute thread-id encoding %u", shader.thread_id_components);
    if (shader.vgprs < shader.thread_id_components + 1)
        return failed(error, size, "compute thread-id profile %u exceeds declared VGPR allocation %u",
                      shader.thread_id_components, shader.vgprs);
    if (shader.workgroup_id_enables & ~1u)
        return failed(error, size, "compute Y or Z workgroup-id SGPRs are not modeled");
    if (shader.workgroup_size_enabled) return failed(error, size, "packed compute workgroup size is not modeled");
    const MTLSize limits = x->device.maxThreadsPerThreadgroup;
    const NSUInteger axes[3] = {limits.width, limits.height, limits.depth};
    uint64_t local_count = 1;
    for (unsigned axis = 0; axis < 3; ++axis) {
        if (!shader.threads[axis] || shader.threads[axis] > axes[axis] || shader.threads[axis] > GCN_WAVE_LANES)
            return failed(error, size, "compute local dimensions exceed the positive, single-wave profile");
        local_count *= shader.threads[axis];
        if (!groups[axis] || groups[axis] > MAX_COMPUTE_GROUPS || (axis && groups[axis] != 1))
            return failed(error, size, "compute dispatch supports 1..65535 X workgroups and one Y/Z workgroup");
    }
    if (local_count > GCN_WAVE_LANES) return failed(error, size, "compute workgroups larger than one logical GCN wave are not modeled");
    uint32_t user_read = 0; MetalComputeResources resources;
    id<MTLComputePipelineState> pipeline = compute_pipeline_for(x,shader,state.compute_user,state.compute_user_set,resources,user_read,error,size);
    if (!pipeline || check_user_data("compute", user_read, state.compute_user_set, error, size)) return -1;
    if (local_count > pipeline.maxTotalThreadsPerThreadgroup)
        return failed(error, size, "compute local size exceeds the compiled Metal pipeline limit");
    *static_cast<volatile uint32_t *>(x->stop.contents) = 0;
    id<MTLCommandBuffer> command = [x->queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    if (!command || !encoder) return failed(error, size, "Metal compute encoder allocation failed");
    [encoder setComputePipelineState:pipeline];
    [encoder setBytes:state.compute_user length:sizeof state.compute_user atIndex:0];
    for (unsigned i = 0; i < resources.image_count; ++i) [encoder setTexture:resources.textures[i] atIndex:i];
    [encoder useResource:x->memory usage:MTLResourceUsageRead | MTLResourceUsageWrite];
    [encoder useResource:x->stop usage:MTLResourceUsageRead | MTLResourceUsageWrite];
    [encoder dispatchThreadgroups:MTLSizeMake(groups[0], groups[1], groups[2])
           threadsPerThreadgroup:MTLSizeMake(shader.threads[0], shader.threads[1], shader.threads[2])];
    [encoder endEncoding];
    if (complete_commands(x, command, error, size)) return -1;
    for (unsigned i = 0; i < resources.image_count; ++i)
        if (resources.access[i] & GCN_IMAGE_WRITE) store_compute_image(x,resources,i);
    return shader_runtime_stop(x, error, size);
}

/* Snapshot source IDs before the original VS can write guest memory. Capture by
   source vertex ID, preserving the native indexed invocation/cache behavior. The
   second pass only reads outputs; it never re-executes original shader effects. */
struct MetalRectangleDraw {
    id<MTLBuffer> outputs = nil, indices = nil;
};
static int capture_rectangle(rt_executor *x, const MetalState &state, uint32_t count, const MetalIndices *indices,
                             id<MTLFunction> vertex, size_t stride, MetalRectangleDraw &out, char *error, size_t size)
{
    const uint64_t index_bytes = std::max<uint64_t>(count,1) * sizeof(uint32_t);
    if (index_bytes > x->device.maxBufferLength) return failed(error,size,"rectangle source index snapshot exceeds the Metal buffer limit");
    out.indices = [x->device newBufferWithLength:static_cast<NSUInteger>(index_bytes) options:MTLResourceStorageModeShared];
    if (!out.indices) return failed(error,size,"rectangle source index allocation failed");
    auto *ids = static_cast<uint32_t *>(out.indices.contents);
    uint64_t span = 1;
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t id = i;
        if (indices) {
            const size_t width = indices->type == MTLIndexTypeUInt16 ? 2 : 4;
            id = 0; std::memcpy(&id,static_cast<const uint8_t *>(x->view) + indices->offset + size_t(i)*width,width);
        }
        ids[i] = id; span = std::max(span,uint64_t(id)+1);
    }
    if (!stride || span > x->device.maxBufferLength / stride)
        return failed(error,size,"rectangle captured vertex span exceeds the Metal buffer limit");
    out.outputs = [x->device newBufferWithLength:static_cast<NSUInteger>(span * stride) options:MTLResourceStorageModeShared];
    if (!out.outputs) return failed(error,size,"rectangle vertex capture allocation failed");
    id<MTLRenderPipelineState> pipeline = pipeline_for(x,vertex,nil,{},MTLPixelFormatInvalid,
        MTLPixelFormatInvalid,error,size,false);
    if (!pipeline) return -1;
    auto pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.renderTargetWidth = pass.renderTargetHeight = 1; pass.defaultRasterSampleCount = 1;
    auto command = [x->queue commandBuffer]; auto encoder = [command renderCommandEncoderWithDescriptor:pass];
    if (!command || !encoder) return failed(error,size,"rectangle capture encoder allocation failed");
    /* The pinned capture ABI uses this first word only for instancing; the modeled
       profile has one instance. Sparse IDs still require the full span above. */
    const uint32_t indirect[4] = {count,1,0,0};
    *static_cast<volatile uint32_t *>(x->stop.contents) = 0;
    [encoder setRenderPipelineState:pipeline];
    [encoder setVertexBytes:state.user length:sizeof state.user atIndex:0];
    [encoder setVertexBuffer:out.outputs offset:0 atIndex:1];
    [encoder setVertexBytes:indirect length:sizeof indirect atIndex:2];
    [encoder useResource:x->memory usage:MTLResourceUsageRead | MTLResourceUsageWrite stages:MTLRenderStageVertex];
    [encoder useResource:x->stop usage:MTLResourceUsageWrite stages:MTLRenderStageVertex];
    if (indices) [encoder drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:count indexType:MTLIndexTypeUInt32
        indexBuffer:out.indices indexBufferOffset:0];
    else [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:count];
    [encoder endEncoding];
    if (complete_commands(x,command,error,size)) return -1;
    return shader_runtime_stop(x,error,size);
}

struct MetalColorClear {
    uint64_t address = 0, bytes = 0;
    bool pending = false;
};

/* Uniform CMASK states are independent of the order of the per-tile nibbles.
   0 is a full clear; 0xff in every byte is expanded color already in memory. */
static int color_clear(rt_executor *x, const rt_color_target &descriptor, const MetalTarget &target,
                       const MetalDepthAttachments &depth, MetalColorClear &clear, char *error, size_t size)
{
    if (!descriptor.fast_clear) return 0;
    enum { CMASK_BLOCK = 128, MAX_CMASK_BYTES = (1u << 14) * CMASK_BLOCK };
    clear.address = descriptor.cmask_address; clear.bytes = descriptor.cmask_bytes;
    const uint32_t tiles = ((target.width + 7) / 8) * ((target.height + 7) / 8);
    if (clear.address % 256 || clear.bytes % CMASK_BLOCK || clear.bytes < (tiles + 1) / 2 ||
        clear.bytes > MAX_CMASK_BYTES || !pool_range(x,clear.address,clear.bytes))
        return failed(error,size,"CMASK range or alignment is outside the modeled profile");
    if (depth.htile_span && overlap(clear.address,clear.bytes,depth.htile_address,depth.htile_span))
        return failed(error,size,"CMASK overlaps HTILE");
    if (overlap(clear.address,clear.bytes,target.address,rt_tiling_size(&target.layout,1)))
        return failed(error,size,"CMASK overlaps the color target");
    for (const auto *plane : {&depth.z,&depth.stencil})
        if (plane->texture && overlap(clear.address,clear.bytes,plane->address,rt_tiling_size(&plane->layout.tiles,plane->slice + 1)))
            return failed(error,size,"CMASK overlaps a depth or stencil plane");
    const auto *bits = static_cast<const uint8_t *>(x->view) + clear.address - x->guest_base;
    if (bits[0] != 0 && bits[0] != 0xff)
        return failed(error,size,"unmodeled CMASK clear or compression code");
    if (!std::all_of(bits,bits + clear.bytes,[first = bits[0]](uint8_t byte) { return byte == first; }))
        return failed(error,size,"partly cleared or compressed CMASK is not modeled");
    clear.pending = bits[0] == 0;
    return 0;
}

static int draw(rt_executor *x, const MetalState &state, uint32_t count, char *error, size_t size,
                 const MetalIndices *indices = nullptr)
{
    const bool rectangle = state.primitive_set && state.primitive == DI_PT_RECTLIST;
    if (rectangle && (count % 3 || count > UINT32_MAX / 2))
        return failed(error,size,"rectangle lists require complete triples and a bounded expanded count");
    if (!state.bound_colors && !(state.depth_set && (state.depth & (Z_ENABLE | STENCIL_ENABLE | DEPTH_BOUNDS_ENABLE))) &&
        (!state.pixel_set || state.pixel.code))
        return failed(error,size,"a draw has no color target or depth/stencil attachment");
    if (!state.viewport_set || !state.vertex_set || !state.pixel_set)
        return failed(error, size, "a draw requires viewport, vertex and pixel shader state");
    MetalColorOutputs outputs;
    if (shader_profile(state, outputs.declared, error, size)) return -1;
    if (!state.color_control_set || (state.color_control & COLOR_MODE_MASK)) {
        const unsigned candidates = state.pixel.code ? state.bound_colors & outputs.declared : state.bound_colors;
        for (unsigned slot = 0; slot < RT_COLOR_TARGETS; ++slot) {
            if (!(candidates & (1u << slot))) continue;
            const unsigned mask = state.target_mask_set ? color_nibble(state.target_mask,slot) : RGBA_MASK;
            if (mask && mask != RGBA_MASK)
                return failed(error,size,"colour write mask %#x on slot %u: only all four channels are drawn yet",mask,slot);
            if (mask) outputs.enabled |= 1u << slot;
        }
    }
    uint32_t zmin_bits, zmax_bits;
    std::memcpy(&zmin_bits, &state.zmin, sizeof zmin_bits); std::memcpy(&zmax_bits, &state.zmax, sizeof zmax_bits);
    if ((zmin_bits & 0x7fffffffu) || zmax_bits != 0x3f800000u)
        return failed(error, size, "viewport zmin/zmax must use the standard 0,1 clip bounds");
    for (unsigned axis = 0; axis < 3; ++axis)
        if (!std::isfinite(state.scale[axis]) || !std::isfinite(state.translate[axis]))
            return failed(error, size, "viewport contains a non-finite value");
    for (unsigned axis = 0; axis < 2; ++axis)
        if (std::fabs(state.scale[axis]) > static_cast<float>(MAX_DIMENSION) ||
            std::fabs(state.translate[axis]) > static_cast<float>(MAX_DIMENSION))
            return failed(error, size, "viewport exceeds the executor's coordinate range");
    if (state.scale[0] <= 0 || state.scale[1] == 0)
        return failed(error, size, "viewport scale is not supported");
    /* Preserve the affine Z transform. The depth buffer clamps the transformed value,
       so clipping the endpoints here would change even in-range depth values. */
    const float far_depth = state.translate[2] + state.scale[2];
    if (!std::isfinite(far_depth))
        return failed(error, size, "viewport depth endpoint is not finite");
    MetalDepthAttachments depth;
    if (depth_attachments(x,state,depth,error,size)) return -1;
    const bool has_depth = depth.z.texture || depth.stencil.texture;
    const bool vertex_only = !state.bound_colors && !has_depth && !state.pixel.code;
    if (!state.bound_colors && !has_depth && !vertex_only)
        return failed(error,size,"a draw has no color target or depth/stencil attachment");
    const bool raster_rectangle = rectangle && !vertex_only;
    if (!state.pixel.code && !vertex_only && (outputs.enabled || !has_depth))
        return failed(error,size,"a draw with no pixel shader requires depth/stencil and no color writes");
    MetalColorClear clear;
    /* Keep one bound target as the raster extent when all color writes are masked. */
    const unsigned attachments = outputs.enabled ? outputs.enabled : state.bound_colors & (0u - state.bound_colors);
    std::array<MetalTarget *,RT_COLOR_TARGETS> targets{};
    MetalColorAttachments colors;
    uint32_t width = vertex_only ? 1 : depth.width, height = vertex_only ? 1 : depth.height;
    for (unsigned slot = 0; slot < RT_COLOR_TARGETS; ++slot) {
        const unsigned bit = 1u << slot;
        if (!(attachments & bit)) continue;
        auto &color = colors[slot];
        color.write = (outputs.enabled & bit) != 0;
        if (color.write && blend_state(state,slot,color.blend,error,size)) return -1;
        const auto &descriptor = state.colors[slot];
        if (!(attachments & (bit - 1))) { width = descriptor.pitch; height = descriptor.height; }
        if (width != descriptor.pitch || height != descriptor.height)
            return failed(error,size,"color attachment extents differ");
        if (descriptor.fast_clear && (state.bound_colors != 1 || descriptor.format != COLOR_8_8_8_8))
            return failed(error,size,"CMASK clear requires one 8_8_8_8 attachment at slot zero");
        MetalTarget *target = target_for(x,descriptor,error,size);
        if (!target) return -1;
        if (descriptor.fast_clear && color_clear(x,descriptor,*target,depth,clear,error,size)) return -1;
        color.format = target->format;
        const uint64_t span = rt_tiling_size(&target->layout,1);
        if (depth.htile_span && overlap(target->address,span,depth.htile_address,depth.htile_span))
            return failed(error,size,"color target overlaps HTILE");
        for (const auto *other : targets)
            if (other && overlap(target->address,span,other->address,rt_tiling_size(&other->layout,1)))
                return failed(error,size,"overlapping color attachments are not modeled");
        for (const auto *p : {&depth.z,&depth.stencil})
            if (p->texture && overlap(target->address,span,p->address,rt_tiling_size(&p->layout.tiles,p->slice + 1)))
                return failed(error,size,"overlapping color and depth/stencil attachments are not modeled");
        targets[slot] = target;
    }
    if (has_depth && (depth.width < width || depth.height < height))
        return failed(error,size,"depth/stencil extent is smaller than the color target");
    MTLScissorRect scissor;
    if (screen_scissor(state,width,height,scissor,error,size) || viewport_scissor(state,scissor,error,size)) return -1;
    MetalPixelResources resources;
    if (state.pixel.code && pixel_resources(x,state,resources,error,size)) return -1;
    MetalRectangleShader rectangle_shader;
    uint32_t vertex_read = 0, pixel_read = 0;
    const MetalVertexInstancing instancing{state.vertex.vgpr_inputs,
        {state.step_rates[0], state.step_rates[1]}, state.step_rates_set};
    id<MTLFunction> vertex = shader_for(x, true, state.vertex.code, state.vertex.user_sgprs,
                                      state.vertex.output_control, state.vertex.parameter_count, state.scale[1] > 0,
                                      state.user[0], state.user_set[0], nullptr, vertex_read, error, size, raster_rectangle ? &rectangle_shader : nullptr, instancing, {}, vertex_only);
    if (!vertex) return -1;
    const uint32_t pixel_control = state.pixel.input_address | state.pixel.barycentric_control;
    id<MTLFunction> pixel = state.pixel.code ? shader_for(x, false, state.pixel.code, state.pixel.user_sgprs, pixel_control,
                                             state.pixel.interpolated, false, state.user[1], state.user_set[1], &resources, pixel_read, error, size, nullptr, {}, outputs) : nil;
    if (state.pixel.code && !pixel) return -1;
    if (check_user_data("vertex", vertex_read, state.user_set[0], error, size) ||
        check_user_data("pixel", pixel_read, state.user_set[1], error, size)) return -1;
    id<MTLRenderPipelineState> pipeline = pipeline_for(x,raster_rectangle ? rectangle_shader.raster : vertex,pixel,colors,
        depth.z.texture ? depth.z.texture.pixelFormat : MTLPixelFormatInvalid,
        depth.stencil.texture ? depth.stencil.texture.pixelFormat : MTLPixelFormatInvalid,error,size,!vertex_only);
    if (!pipeline) return -1;
    MetalRectangleDraw captured;
    if (raster_rectangle && capture_rectangle(x,state,count,indices,vertex,rectangle_shader.stride,captured,error,size)) return -1;
    load_depth_plane(x,depth.z,depth.clear ? &depth.clear_depth : nullptr);
    load_depth_plane(x,depth.stencil);
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.renderTargetWidth = width; pass.renderTargetHeight = height;
    if (vertex_only) pass.defaultRasterSampleCount = 1;
    for (unsigned slot = 0; slot < targets.size(); ++slot) if (auto *target = targets[slot]) {
        load_target(x,*target,clear.pending ? state.clear_words[slot] : nullptr);
        auto *attachment = pass.colorAttachments[slot];
        attachment.texture = target->texture;
        attachment.loadAction = MTLLoadActionLoad; attachment.storeAction = MTLStoreActionStore;
    }
    if (depth.z.texture) {
        pass.depthAttachment.texture = depth.z.texture;
        pass.depthAttachment.loadAction = MTLLoadActionLoad; pass.depthAttachment.storeAction = MTLStoreActionStore;
    }
    if (depth.stencil.texture) {
        pass.stencilAttachment.texture = depth.stencil.texture;
        pass.stencilAttachment.loadAction = MTLLoadActionLoad; pass.stencilAttachment.storeAction = MTLStoreActionStore;
    }
    std::memset(x->stop.contents, 0, sizeof(MetalShaderStops));
    /* Keep native index offsets within one host page, without a CPU index copy.
       The command also retains x->memory through useResource below, so its mapping
       remains alive while this page-aligned alias is bound, including failed waits. */
    id<MTLBuffer> index_buffer = x->memory;
    NSUInteger native_index_offset = indices ? indices->offset : 0;
    if (indices && indices->offset > UINT32_MAX) {
        const uint64_t page = static_cast<uint64_t>(getpagesize());
        const uint64_t begin = indices->offset - indices->offset % page;
        const uint64_t end = indices->offset + static_cast<uint64_t>(count) *
            (indices->type == MTLIndexTypeUInt16 ? 2u : 4u);
        const uint64_t rounded_end = end + (page - end % page) % page;
        index_buffer = [x->device newBufferWithBytesNoCopy:static_cast<uint8_t *>(x->view) + begin
            length:static_cast<NSUInteger>(rounded_end - begin) options:MTLResourceStorageModeShared deallocator:nil];
        if (!index_buffer) return failed(error,size,"Metal refused the high-offset index buffer window");
        native_index_offset = static_cast<NSUInteger>(indices->offset - begin);
    }
    id<MTLCommandBuffer> command = [x->queue commandBuffer];
    if (!command) return failed(error,size,"Metal draw command allocation failed");
    if (has_depth) {
        auto blit = [command blitCommandEncoder];
        if (!blit) return failed(error,size,"Metal depth upload encoder allocation failed");
        copy_depth_plane(blit,depth.z,true); copy_depth_plane(blit,depth.stencil,true); [blit endEncoding];
    }
    id<MTLRenderCommandEncoder> encoder = [command renderCommandEncoderWithDescriptor:pass];
    if (!command || !encoder) return failed(error, size, "Metal draw encoder allocation failed");
    [encoder setRenderPipelineState:pipeline]; [encoder setCullMode:MTLCullModeNone];
    [encoder setDepthStencilState:depth.state]; [encoder setFrontFacingWinding:MTLWindingCounterClockwise];
    [encoder setStencilFrontReferenceValue:depth.reference[0] backReferenceValue:depth.reference[1]];
    if (state.clip_control & (CLIP_DISABLE | ZCLIP_NEAR_DISABLE | ZCLIP_FAR_DISABLE)) [encoder setDepthClipMode:MTLDepthClipModeClamp];
    const double sy = std::fabs(state.scale[1]);
    const MTLViewport viewport = {state.translate[0] - state.scale[0], state.translate[1] - sy,
        2 * state.scale[0], 2 * sy, state.translate[2], far_depth};
    [encoder setViewport:viewport];
    [encoder setScissorRect:scissor];
    [encoder setVertexBytes:state.user length:sizeof state.user atIndex:0];
    [encoder setFragmentBytes:state.user length:sizeof state.user atIndex:0];
    if (raster_rectangle) {
        [encoder setVertexBuffer:captured.outputs offset:0 atIndex:1];
        [encoder setVertexBuffer:captured.indices offset:0 atIndex:2];
    }
    for (unsigned i = 0; i < resources.image_count; ++i) [encoder setFragmentTexture:resources.textures[i] atIndex:i];
    for (unsigned i = 0; i < resources.sampler_count; ++i) [encoder setFragmentSamplerState:resources.states[i] atIndex:i];
    [encoder useResource:x->memory usage:MTLResourceUsageRead | MTLResourceUsageWrite stages:MTLRenderStageVertex | MTLRenderStageFragment];
    [encoder useResource:x->stop usage:MTLResourceUsageRead | MTLResourceUsageWrite stages:MTLRenderStageVertex | MTLRenderStageFragment];
    const MTLPrimitiveType primitive = state.primitive_set && state.primitive == DI_PT_TRISTRIP
        ? MTLPrimitiveTypeTriangleStrip : MTLPrimitiveTypeTriangle;
    if (raster_rectangle) [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:count * 2];
    else if (indices)
        [encoder drawIndexedPrimitives:primitive indexCount:count indexType:indices->type
            indexBuffer:index_buffer indexBufferOffset:native_index_offset instanceCount:state.instances baseVertex:0 baseInstance:0];
    else [encoder drawPrimitives:primitive vertexStart:0 vertexCount:count instanceCount:state.instances baseInstance:0];
    [encoder endEncoding];
    if (depth.z.write || depth.stencil.write) {
        auto blit = [command blitCommandEncoder];
        if (!blit) return failed(error,size,"Metal depth readback encoder allocation failed");
        copy_depth_plane(blit,depth.z,false); copy_depth_plane(blit,depth.stencil,false); [blit endEncoding];
    }
    if (complete_commands(x,command,error,size)) return -1;
    if (fragment_quad_runtime_stop(x,error,size)) return -1;
    for (unsigned slot = 0; slot < targets.size(); ++slot) if (auto *target = targets[slot]) {
        if (colors[slot].write || clear.pending) store_target(x,*target);
        if (clear.pending) std::memset(static_cast<uint8_t *>(x->view) + clear.address - x->guest_base,0xff,clear.bytes);
        target->initialized = true;
    }
    store_depth_plane(x,depth.z); store_depth_plane(x,depth.stencil);
    expand_depth_htile(x,depth);
    return shader_runtime_stop(x, error, size);
}

/* Raw _2 packets program their own DMA bound; logical offset calls use retained INDEX_SIZE. AMD's
   SI guide shifts INDEX_OFFSET by index width and adds INDEX_BASE; the register manual
   describes MAX_SIZE as the number of good fetches from that effective base. Zero filling
   beyond the bound is deliberately unsupported. No address is fetched when count is zero. */
static int draw_indexed(rt_executor *x, MetalState &state, uint32_t header, uint32_t maximum, uint64_t address,
                         uint32_t index_offset, bool use_index_base, bool has_packet_fields, uint32_t count, uint32_t initiator,
                         char *error, size_t size)
{
    constexpr uint32_t DRAW_INDEX_2_HEADER = 0xc0042700u, DRAW_INDEX_OFFSET_2_HEADER = 0xc0033500u;
    if (has_packet_fields) {
        if (header & PM4_PREDICATE) return failed(error, size, "predicated indexed draws are not supported");
        if (header != (use_index_base ? DRAW_INDEX_OFFSET_2_HEADER : DRAW_INDEX_2_HEADER))
            return failed(error, size, "unsupported indexed packet header");
        if (initiator != DRAW_INITIATOR_DMA)
            return failed(error, size, "draw initiator %#x: only DMA source and major mode 0 are drawn", initiator);
        if (count > maximum) return failed(error, size, "indexed draw beyond MAX_SIZE requires DMA zero filling, which is not supported");
    } else {
        // The logical offset API carries no packet fields; INDEX_SIZE bounds its buffer.
        if (!state.index_base_set) return failed(error, size, "legacy indexed draw requires INDEX_BASE");
        if (state.index_size_set && static_cast<uint64_t>(index_offset) + count > state.index_size)
            return failed(error, size, "legacy indexed draw exceeds INDEX_BUFFER_SIZE");
    }
    /* Public evidence does not settle the direct packet's effect on the CP's saved INDEX_BASE.
       Require a fresh explicit base before a later nonempty offset draw instead of guessing. */
    if (!use_index_base) state.index_base_current = false;
    if (!state.index_type_set) return failed(error, size, "indexed draw requires INDEX_TYPE");
    if (state.index_type != VGT_INDEX_16 && state.index_type != VGT_INDEX_32)
        return failed(error, size, "index type %#x: only 16/32-bit indices without byte swapping are drawn", state.index_type);
    const uint64_t width = state.index_type == VGT_INDEX_16 ? 2 : 4;
    MetalIndices indices{state.index_type == VGT_INDEX_16 ? MTLIndexTypeUInt16 : MTLIndexTypeUInt32, 0};
    if (count) {
        if (use_index_base) {
            if (!state.index_base_set) return failed(error, size, "indexed offset draw requires INDEX_BASE");
            if (!state.index_base_current)
                return failed(error, size, "indexed offset draw after direct draw requires a fresh INDEX_BASE");
            const uint64_t delta = static_cast<uint64_t>(index_offset) * width;
            if (delta > UINT64_MAX - state.index_base) return failed(error, size, "index base plus offset overflows");
            address = state.index_base + delta;
        }
        if (address % width) return failed(error, size, "index address is not aligned to its element width");
        const uint64_t bytes = static_cast<uint64_t>(count) * width;
        if (address < x->guest_base || address - x->guest_base > x->size || bytes > x->size - (address - x->guest_base))
            return failed(error, size, "fetched index bytes are outside the GPU-visible pool");
        indices.offset = static_cast<NSUInteger>(address - x->guest_base);
    }
    if (check_state(state, error, size)) return -1;
    /* Metal always interprets its maximum-width index as a strip restart. Guest restart
       state is not modeled here: refuse that incompatible value, never silently cut a strip.
       Only inspect the fetched range, after its address, alignment and DMA bounds passed. */
    if (count && state.primitive_set && state.primitive == DI_PT_TRISTRIP) {
        const auto *source = static_cast<const uint8_t *>(x->view) + indices.offset;
        const uint32_t restart = width == 2 ? UINT16_MAX : UINT32_MAX;
        for (uint32_t i = 0; i < count; ++i) {
            uint32_t value = 0;
            std::memcpy(&value, source + static_cast<uint64_t>(i) * width, static_cast<size_t>(width));
            if (value == restart)
                return failed(error, size, "indexed triangle strip contains a Metal restart index; guest restart state is not modeled");
        }
    }
    return draw(x, state, count, error, size, &indices);
}

/* Reset only GPU state: completed targets, compiled shaders and device failure remain. */
extern "C" void rt_executor_reset(rt_executor *x)
{
    if (!x) return;
    x->state = MetalState{};
    for (MetalQueueState &queue : x->queue_states) queue = MetalQueueState{};
    x->call_queue = RT_EXECUTOR_GRAPHICS_QUEUE;
}

extern "C" int rt_executor_select_queue(rt_executor *x, unsigned queue, char *error, size_t error_size)
{
    if (!x || x->failed) return failed(error, error_size, "a usable executor is required");
    if (queue >= RT_EXECUTOR_QUEUES) return failed(error, error_size, "calls from queue %u (queues 0-%d)", queue, RT_EXECUTOR_QUEUES - 1);
    if (queue == x->call_queue) return 0;
    MetalState &state = x->state;
    MetalQueueState &from = x->queue_states[x->call_queue], &to = x->queue_states[queue];
    from.compute = state.compute, from.compute_set = state.compute_set, from.compute_user_set = state.compute_user_set;
    std::memcpy(from.compute_user, state.compute_user, sizeof from.compute_user);
    state.compute = to.compute, state.compute_set = to.compute_set, state.compute_user_set = to.compute_user_set;
    std::memcpy(state.compute_user, to.compute_user, sizeof state.compute_user);
    x->call_queue = queue;
    return 0;
}

extern "C" int rt_executor_run(rt_executor *x, uint64_t buffer, uint32_t bytes, char *error, size_t error_size)
{
    if (!x || x->failed) return failed(error, error_size, "a usable executor is required");
    size_t count = 0;
    const rt_render_call *calls = rt_render_submitted(buffer, bytes, &count);
    if (count == SIZE_MAX) return failed(error, error_size, "no memory for a buffer's calls");
    return rt_executor_run_calls(x, calls, count, error, error_size);
}

/* Metal runs each buffer's calls to completion (rt_executor_run_calls), so a submission has run when
   it returns: the ticket is only counted, and waiting for it returns at once. */
extern "C" int rt_executor_submit_calls(rt_executor *x, const rt_render_call *calls, size_t count, uint64_t *ticket, char *error,
                                        size_t error_size)
{
    static uint64_t submitted;
    if (rt_executor_run_calls(x, calls, count, error, error_size)) return -1;
    *ticket = ++submitted;
    return 0;
}

/* Recording runs the calls to completion too: there is no open batch to hand over. */
extern "C" int rt_executor_record_calls(rt_executor *x, const rt_render_call *calls, size_t count, uint64_t *ticket, char *error,
                                        size_t error_size)
{
    return rt_executor_submit_calls(x, calls, count, ticket, error, error_size);
}

/* Its shaders are translated without table snapshots (runtime/table_snapshot.h), and each buffer runs
   to completion as it is recorded, so the snapshots are not needed. */
extern "C" int rt_executor_record_calls_with_tables(rt_executor *x, const rt_render_call *calls, const rt_table_words *, size_t count,
                                                    uint64_t *ticket, char *error, size_t error_size)
{
    return rt_executor_record_calls(x, calls, count, ticket, error, error_size);
}

extern "C" int rt_executor_submit(rt_executor *x, char *error, size_t error_size)
{
    return !x || x->failed ? failed(error, error_size, "a usable executor is required") : 0;
}

extern "C" int rt_executor_wait_ticket(rt_executor *, uint64_t, char *, size_t) { return 0; }
extern "C" uint64_t rt_executor_done_ticket(rt_executor *) { return UINT64_MAX; } /* each buffer has run when its call returns */
extern "C" void rt_executor_set_wait_limit(rt_executor *, uint64_t) {}
extern "C" int rt_executor_cpu_write_ready(rt_executor *, uint64_t, uint64_t) { return 1; } /* no work is left running */
extern "C" void rt_executor_cpu_writes(rt_executor *, uint64_t, uint64_t) {} /* Metal keeps no copies of guest memory on the GPU */
extern "C" void rt_executor_deferred_writes(rt_executor *, uint64_t, uint64_t) {}

/* Metal runs each buffer to completion with its targets in memory and never guards them: nothing to resolve. */
extern "C" int rt_executor_resolve(rt_executor *, uint64_t, uint64_t, char *, size_t) { return 0; }

/* Metal runs each buffer to completion before the renderer performs a step: the renderer fills the memory itself. */
extern "C" int rt_executor_fill(rt_executor *, uint64_t, uint64_t, uint32_t, uint64_t *, char *, size_t) { return 1; }
extern "C" int rt_executor_copy(rt_executor *, uint64_t, int, uint64_t, int, uint64_t, uint64_t *, char *, size_t) { return 1; }

extern "C" int rt_executor_finish(rt_executor *x, char *error, size_t error_size)
{
    return !x || x->failed ? failed(error, error_size, "a usable executor is required") : 0;
}

/* The renderer copies calls before queuing them and may split them at a GPU step.
   Consume that copy directly, retaining the state set by earlier fragments. */
extern "C" int rt_executor_run_calls(rt_executor *x, const rt_render_call *calls, size_t count,
                                      char *error, size_t error_size)
{
    if (!x || x->failed) return failed(error, error_size, "a usable executor is required");
    @autoreleasepool {
        @try {
            try {
                MetalState &state = x->state;
                for (size_t i = 0; i < count; ++i) {
                    const rt_render_call &call = calls[i];
                    switch (call.kind) {
                    case RT_CALL_COLOR_TARGET: {
                        const auto &color = call.u.color_target;
                        if (color.slot >= RT_COLOR_TARGETS)
                            return failed(error,error_size,"render target slot %u is outside the modeled range",color.slot);
                        const unsigned bit = 1u << color.slot;
                        state.colors[color.slot] = color.target;
                        if (color.enabled) state.bound_colors |= bit;
                        else state.bound_colors &= ~bit;
                        break;
                    }
                    case RT_CALL_VIEWPORT:
                        if (call.u.viewport.index) return failed(error, error_size, "only viewport 0 is drawn yet");
                        std::memcpy(state.scale, call.u.viewport.scale, sizeof state.scale);
                        std::memcpy(state.translate, call.u.viewport.translate, sizeof state.translate); state.viewport_set = true;
                        state.zmin = call.u.viewport.zmin; state.zmax = call.u.viewport.zmax;
                        break;
                    case RT_CALL_VERTEX_SHADER: state.vertex = call.u.vertex_shader; state.vertex_set = true; break;
                    case RT_CALL_PIXEL_SHADER: state.pixel = call.u.pixel_shader; state.pixel_set = true; break;
                    case RT_CALL_COMPUTE_SHADER: state.compute = call.u.compute_shader; state.compute_set = true; break;
                    case RT_CALL_DISPATCH:
                        if (dispatch_compute(x, state, call.u.dispatch.groups, error, error_size)) return -1;
                        break;
                    case RT_CALL_USER_DATA: {
                        if (call.u.user_data.stage == RT_STAGE_COMPUTE) {
                            const auto &data = call.u.user_data;
                            if (!data.count || data.count > RT_USER_DATA_MAX_WORDS ||
                                data.slot > GCN_USER_SGPR_MAX || data.count > GCN_USER_SGPR_MAX - data.slot)
                                return failed(error, error_size, "compute user-data range exceeds the modeled slots");
                            std::memcpy(&state.compute_user[data.slot], data.words, data.count * sizeof(uint32_t));
                            for (unsigned word = 0; word < data.count; ++word)
                                state.compute_user_set |= 1u << (data.slot + word);
                            break;
                        }
                        int stage = call.u.user_data.stage == RT_STAGE_VERTEX ? 0 : call.u.user_data.stage == RT_STAGE_PIXEL ? 1 : -1;
                        if (stage < 0) return failed(error, error_size, "only vertex and pixel user data are drawn yet");
                        std::memcpy(&state.user[stage][call.u.user_data.slot], call.u.user_data.words, call.u.user_data.count * sizeof(uint32_t));
                        for (unsigned word = 0; word < call.u.user_data.count; ++word)
                            state.user_set[stage] |= 1u << (call.u.user_data.slot + word);
                        break;
                    }
                    case RT_CALL_REGISTER:
                        if (set_register(state, call.u.reg.address, call.u.reg.value))
                            return failed(error, error_size, "register %#x: the executor does not interpret it yet", call.u.reg.address);
                        break;
                    case RT_CALL_INSTANCES: state.instances = call.u.instances.count ? call.u.instances.count : 1; break; /* 0 is one instance (VGT_NUM_INSTANCES) */
                    case RT_CALL_INDEX_TYPE: state.index_type = call.u.index_type.type; state.index_type_set = true; break;
                    case RT_CALL_INDEX_BASE:
                        state.index_base = call.u.index_base.address; state.index_base_set = true; state.index_base_current = true; break;
                    case RT_CALL_INDEX_SIZE:
                        state.index_size = call.u.index_size.count; state.index_size_set = true; break;
                    case RT_CALL_DRAW_AUTO: {
                        if (check_state(state, error, error_size)) return -1;
                        if (draw(x, state, call.u.draw_auto.index_count, error, error_size)) return -1;
                        break;
                    }
                    case RT_CALL_DRAW_INDEXED: {
                        const auto &indexed = call.u.draw_indexed;
                        if (draw_indexed(x, state, indexed.header, indexed.max_size, indexed.address, 0, false, true,
                            indexed.index_count, indexed.initiator, error, error_size)) return -1;
                        break;
                    }
                    case RT_CALL_DRAW_INDEX_OFFSET: {
                        const auto &indexed = call.u.draw_index;
                        if (indexed.has_packet_fields > 1 || (!indexed.has_packet_fields &&
                            (indexed.header || indexed.max_size || indexed.initiator)))
                            return failed(error, error_size, "inconsistent indexed packet-field tag");
                        if (draw_indexed(x, state, indexed.header, indexed.max_size, 0, indexed.first, true,
                            indexed.has_packet_fields != 0, indexed.count, indexed.initiator, error, error_size)) return -1;
                        break;
                    }
                    default: return failed(error, error_size, "render call kind %u is outside the Metal draw profile", static_cast<unsigned>(call.kind));
                    }
                }
                return 0;
            } catch (const std::exception &exception) { return failed(error, error_size, "Metal allocation: %s", exception.what()); }
        } @catch (NSException *exception) { x->failed = true; return failed(error, error_size, "Metal exception: %s", exception.reason.UTF8String); }
    }
}

extern "C" int rt_executor_read_target(rt_executor *x, uint64_t address, uint32_t *bgra, uint32_t width, uint32_t height,
                                        char *error, size_t error_size)
{
    if (!x || x->failed || !bgra || !width || !height) return failed(error, error_size, "usable executor, destination and nonzero dimensions required");
    for (const auto &target : x->targets) if (target.address == address) {
        if (!target.initialized || width > target.width || height > target.height)
            return failed(error, error_size, "read size is past the completed render target");
        if (target.layout.element_bytes != sizeof(uint32_t) || target.format == MTLPixelFormatRG11B10Float)
            return failed(error,error_size,"only 8_8_8_8 color targets can be read as BGRA");
        @try {
            const auto *tiled = static_cast<const uint8_t *>(x->view) + target.address - x->guest_base;
            rt_tiling_detile(&target.layout, tiled, reinterpret_cast<uint8_t *>(bgra), width, height, 1);
            if (target.format == MTLPixelFormatRGBA8Unorm || target.format == MTLPixelFormatRGBA8Unorm_sRGB)
                for (size_t i = 0; i < static_cast<size_t>(width) * height; ++i) {
                    uint32_t pixel = bgra[i]; bgra[i] = (pixel & 0xff00ff00u) | (pixel & 0xffu) << 16 | (pixel >> 16 & 0xffu);
                }
            return 0;
        } @catch (NSException *exception) { x->failed = true; return failed(error, error_size, "Metal readback: %s", exception.reason.UTF8String); }
    }
    return failed(error, error_size, "no draw has used that render target");
}

/* Flip copies (runtime/render_executor.h): Metal runs calls as they are recorded, so a snapshot reads
   the target at once (rt_executor_read_target) into a copy of its own; its ticket is 0. */
namespace {
struct MetalSnapshot {
    std::vector<uint32_t> pixels;
    uint32_t width = 0, height = 0;
    std::atomic<int> held{0};
};
constexpr unsigned METAL_SNAPSHOTS = 4;
MetalSnapshot metal_snapshots[METAL_SNAPSHOTS];
unsigned metal_next_snapshot;
}

extern "C" int rt_executor_snapshot_target(rt_executor *x, uint64_t address, rt_executor_snapshot *snapshot, char *error, size_t error_size)
{
    if (!x || x->failed) return failed(error, error_size, "a usable executor is required");
    uint32_t width = 0, height = 0;
    for (const auto &target : x->targets)
        if (target.address == address) width = target.width, height = target.height;
    if (!width || !height) return failed(error, error_size, "no draw has used a render target at %#llx", (unsigned long long)address);
    const unsigned slot = metal_next_snapshot;
    metal_next_snapshot = (slot + 1) % METAL_SNAPSHOTS;
    MetalSnapshot &copy = metal_snapshots[slot];
    while (copy.held.load()) std::this_thread::yield();
    copy.pixels.resize((size_t)width * height);
    if (rt_executor_read_target(x, address, copy.pixels.data(), width, height, error, error_size)) return -1;
    copy.width = width, copy.height = height;
    copy.held.store(1);
    snapshot->ticket = 0, snapshot->slot = slot;
    return 0;
}

extern "C" int rt_executor_read_snapshot(rt_executor *, const rt_executor_snapshot *snapshot, uint32_t *bgra, uint32_t width, uint32_t height,
                                         char *error, size_t error_size)
{
    if (snapshot->slot >= METAL_SNAPSHOTS) return failed(error, error_size, "no such snapshot");
    const MetalSnapshot &copy = metal_snapshots[snapshot->slot];
    if (width > copy.width || height > copy.height) return failed(error, error_size, "read size is past the copied target");
    for (uint32_t y = 0; y < height; y++) std::memcpy(bgra + (size_t)y * width, copy.pixels.data() + (size_t)y * copy.width, (size_t)width * 4);
    return 0;
}

extern "C" void rt_executor_release_snapshot(rt_executor *, const rt_executor_snapshot *snapshot)
{
    if (snapshot->slot < METAL_SNAPSHOTS) metal_snapshots[snapshot->slot].held.store(0);
}

extern "C" void rt_executor_close(rt_executor *x) { delete x; }
