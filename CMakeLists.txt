# SPDX-License-Identifier: GPL-2.0-or-later
cmake_minimum_required(VERSION 3.20)
project(paleblood C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)   # editors: ln -s build/compile_commands.json .
# Verification proves the code as it is built, so every build is an optimized one unless asked
# otherwise (CI builds Release too).
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()
add_compile_options(-Wall -Wextra -Werror)

option(PB_ENABLE_METAL_EXECUTOR "Build the Metal draw executor and its pinned shader converter" OFF)
option(PB_METAL_ONLY "Build only the standalone macOS Metal platform unit" OFF)
option(PB_ENABLE_METAL_SMOKE_TEST "Build/register the real-device offscreen Metal test" OFF)
option(PB_ENABLE_METAL_PRESENTATION_TEST "Build/register the real-window Metal test" OFF)
if(APPLE AND CMAKE_SYSTEM_NAME STREQUAL "Darwin")
    enable_language(OBJCXX)
    include(cmake/Metal.cmake)
    if(PB_METAL_ONLY)
        return()
    endif()
elseif(PB_METAL_ONLY OR PB_ENABLE_METAL_SMOKE_TEST OR PB_ENABLE_METAL_PRESENTATION_TEST OR PB_ENABLE_METAL_EXECUTOR)
    message(FATAL_ERROR "Metal options require macOS and an Apple SDK")
endif()

enable_testing()
include(cmake/HostLockTests.cmake)
if(APPLE)
    add_subdirectory(test/macos_input)
endif()
if(APPLE)
    add_subdirectory(test/fixed_tsc)
endif()
if(APPLE AND CMAKE_SYSTEM_NAME STREQUAL "Darwin")
    if(CMAKE_OSX_ARCHITECTURES)
        set(PB_GUEST_TLS_ARCH "${CMAKE_OSX_ARCHITECTURES}")
    else()
        set(PB_GUEST_TLS_ARCH "${CMAKE_SYSTEM_PROCESSOR}")
    endif()
    if(PB_GUEST_TLS_ARCH STREQUAL "x86_64")
        include(cmake/DarwinGuestTLS.cmake)
        include(cmake/DarwinGuestPointer.cmake)
    else()
        message(STATUS "owned Darwin guest TLS: configure x86_64 to build its GS-slot qualification tests")
    endif()
endif()
find_package(Python3 REQUIRED COMPONENTS Interpreter)
# LibAtrac9 (third_party/libatrac9, MIT, vendored unmodified): the audio job manager's ATRAC9
# decoder. Its warnings are off: it is code we do not maintain.
file(GLOB PB_ATRAC9_SOURCES CONFIGURE_DEPENDS ${PROJECT_SOURCE_DIR}/third_party/libatrac9/src/*.c)
add_library(atrac9 STATIC ${PB_ATRAC9_SOURCES})
target_include_directories(atrac9 PUBLIC ${PROJECT_SOURCE_DIR}/third_party/libatrac9/src)
target_compile_options(atrac9 PRIVATE -w)
set_target_properties(atrac9 PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_link_libraries(atrac9 PUBLIC m)
add_subdirectory(runtime)
add_subdirectory(game)

add_executable(test_hooks test/test_hooks.c)
target_link_libraries(test_hooks bbrt)
add_test(NAME hooks COMMAND test_hooks)
add_executable(test_plugin test/test_plugin.c runtime/plugin.c runtime/hooks.c)
target_include_directories(test_plugin PRIVATE runtime/include)
target_link_libraries(test_plugin bbrt)
add_test(NAME plugin COMMAND test_plugin)
# The game library's observer calls reach the record the host exports (runtime/render_observer.h).
add_executable(test_render_observer test/test_render_observer.c runtime/render_observer.c)
target_include_directories(test_render_observer PRIVATE runtime/include)
target_link_libraries(test_render_observer ${CMAKE_DL_LIBS} pthread)
set_target_properties(test_render_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME render_observer COMMAND test_render_observer)
# Observe hooks: the observer sees the arguments and the original still runs (runtime/observe_hooks.h).
add_executable(test_observe_hooks test/test_observe_hooks.c)
target_link_libraries(test_observe_hooks bbrt)
set_target_properties(test_observe_hooks PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME observe_hooks COMMAND test_observe_hooks)

add_executable(test_host_hooks test/test_host_hooks.c runtime/host_hooks.c)
target_include_directories(test_host_hooks PRIVATE runtime/include)
add_test(NAME host_hooks COMMAND test_host_hooks)
add_executable(test_capture test/test_capture.cpp)
target_link_libraries(test_capture bbrt)
add_test(NAME capture COMMAND test_capture)
add_executable(test_capture_trace test/test_capture_trace.cpp test/capture_trace_guest.S)
target_link_libraries(test_capture_trace bbrt)
add_test(NAME capture_trace COMMAND test_capture_trace --self-test)
add_test(NAME capture_trace_replay
         COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/test/capture_trace_integration.py $<TARGET_FILE:test_capture_trace>
                 capture_trace_scale capture_trace_stack_args capture_trace_scale_float capture_trace_twice
                 capture_trace_copy capture_trace_use_import capture_trace_thread_counter capture_trace_return_xmm2)
set_tests_properties(capture_trace_replay PROPERTIES
    ENVIRONMENT "CC=${CMAKE_C_COMPILER};BB_LOADER=$<TARGET_FILE:pbloader>")
add_executable(test_capture_hooks test/test_capture_hooks.cpp test/capture_trace_guest.S)
target_link_libraries(test_capture_hooks bbrt)
add_test(NAME capture_hooks COMMAND test_capture_hooks --self-test)
add_test(NAME capture_hooks_original COMMAND test_capture_hooks --original-self-test)
add_test(NAME capture_hooks_native COMMAND test_capture_hooks --native-self-test)
add_test(NAME capture_hooks_many COMMAND test_capture_hooks --many-self-test)
add_test(NAME capture_hooks_replay
         COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/test/capture_trace_integration.py $<TARGET_FILE:test_capture_hooks>
                 capture_trace_scale capture_trace_twice capture_trace_copy capture_trace_use_import
                 capture_trace_leaf_caller)
set_tests_properties(capture_hooks_replay PROPERTIES
    ENVIRONMENT "CC=${CMAKE_C_COMPILER};BB_LOADER=$<TARGET_FILE:pbloader>")
add_executable(test_capture_poc test/test_capture_poc.cpp)
add_test(NAME capture_poc_fail_closed COMMAND test_capture_poc --self-test)
add_test(NAME capture_poc_replay
         COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/test/capture_poc_integration.py $<TARGET_FILE:test_capture_poc>)
set_tests_properties(capture_poc_replay PROPERTIES
    ENVIRONMENT "CC=${CMAKE_C_COMPILER};BB_LOADER=$<TARGET_FILE:pbloader>")
# System library implementations, compiled in directly so the linker keeps every RT_SYSLIB entry
file(GLOB PB_TEST_SYSLIB CONFIGURE_DEPENDS ${PROJECT_SOURCE_DIR}/runtime/syslib/*.c)
# The syslib tests use the display's headless mode only, so they build without its window.
# Each library's tests in their own file (test/syslib_test.h).
file(GLOB PB_TEST_SYSLIB_TESTS CONFIGURE_DEPENDS ${PROJECT_SOURCE_DIR}/test/syslib/*.c)
add_executable(test_syslib test/test_syslib.c ${PB_TEST_SYSLIB_TESTS} runtime/process.c runtime/memory.c runtime/write_watch.c ${PB_TEST_SYSLIB}
               runtime/display/display.c runtime/display/display_window_none.c runtime/renderer/renderer_none.c
               runtime/audio/audio_host_none.c runtime/input/input.c runtime/input/input_script.c runtime/input/input_host_none.c ${PB_MEDIA_SOURCES})
target_include_directories(test_syslib PRIVATE runtime/include)
target_link_libraries(test_syslib PRIVATE atrac9 pbhost_time)
if(TARGET guest_pointer_owned)
    target_link_libraries(test_syslib PRIVATE guest_pointer_owned)
endif()
if(PB_FFMPEG_FOUND)
    # The movie player's tests encode a short movie of their own with the same libraries.
    target_link_libraries(test_syslib PRIVATE PkgConfig::PB_FFMPEG)
    target_compile_definitions(test_syslib PRIVATE PB_TEST_MEDIA=1)
endif()
add_test(NAME syslib COMMAND test_syslib)
include(cmake/HostTimeTests.cmake)
include(cmake/HostThreadTests.cmake)
include(cmake/DarwinDiskGuestTLSTests.cmake)
# The renderer's GCN shader decoder (docs/RENDERER.md), its test, and pbgcn for the shader census.
add_library(pbgcn_decode STATIC runtime/renderer/gcn_decode.c)
target_include_directories(pbgcn_decode PUBLIC runtime/include)
add_executable(test_gcn test/test_gcn.c)
target_link_libraries(test_gcn PRIVATE pbgcn_decode)
add_test(NAME gcn COMMAND test_gcn)
add_executable(pbgcn runtime/renderer/pbgcn.c)
target_link_libraries(pbgcn PRIVATE pbgcn_decode)
# The shader translator (GCN to SPIR-V) and its tests: test_gcn_spirv checks modules with spirv-val
# when it is installed; test_gcn_compute and test_gcn_draw run them on a Vulkan device when there is one.
# The renderer's record of the GPU library's calls (docs/RENDERER.md, phase 3).
add_library(pbrender_calls STATIC runtime/renderer/render_calls.c)
target_include_directories(pbrender_calls PUBLIC runtime/include)
target_link_libraries(pbrender_calls PUBLIC pthread)
add_executable(test_render_calls test/test_render_calls.c)
target_link_libraries(test_render_calls PRIVATE pbrender_calls)
add_test(NAME render_calls COMMAND test_render_calls)
# The GPU's tiled image layouts, for reading images out of guest memory.
add_library(pbtiling STATIC runtime/renderer/tiling.c runtime/renderer/volume_tiling.c)
target_include_directories(pbtiling PUBLIC runtime/include)
add_executable(test_volume_tiling test/test_volume_tiling.c)
target_compile_options(test_volume_tiling PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_volume_tiling PRIVATE pbtiling)
add_test(NAME volume_tiling COMMAND test_volume_tiling)
set_tests_properties(volume_tiling PROPERTIES TIMEOUT 120)
add_executable(test_tiling test/test_tiling.c)
target_link_libraries(test_tiling PRIVATE pbtiling)
add_test(NAME tiling COMMAND test_tiling)
add_executable(test_depth_layout test/test_depth_layout.c)
target_link_libraries(test_depth_layout PRIVATE pbtiling)
add_test(NAME depth_layout COMMAND test_depth_layout)
add_library(pbgcn_spirv STATIC runtime/renderer/spirv.c runtime/renderer/gcn_spirv.c runtime/renderer/rect_list.c runtime/renderer/tile_copy.c
    runtime/renderer/table_snapshot.c runtime/renderer/linear_copy.c)
target_include_directories(pbgcn_spirv PUBLIC runtime/include)
target_link_libraries(pbgcn_spirv PUBLIC pbgcn_decode)
add_executable(test_gcn_spirv test/test_gcn_spirv.c)
target_link_libraries(test_gcn_spirv PRIVATE pbgcn_spirv)
# pbgcn_survey: the translator's coverage survey of a shader program (game/render/tools/shader_survey.py)
add_executable(pbgcn_survey runtime/renderer/pbgcn_survey.c)
target_link_libraries(pbgcn_survey PRIVATE pbgcn_spirv)
add_test(NAME gcn_spirv COMMAND test_gcn_spirv)
add_executable(test_linear_copy test/test_linear_copy.c)
target_link_libraries(test_linear_copy PRIVATE pbgcn_spirv)
add_test(NAME linear_copy COMMAND test_linear_copy)
# Translations kept on disk from one run to the next (runtime/translation_cache.h).
add_library(pbtranslation_cache STATIC runtime/renderer/translation_cache.c)
target_include_directories(pbtranslation_cache PUBLIC runtime/include)
target_link_libraries(pbtranslation_cache PUBLIC pthread)
add_executable(test_translation_cache test/test_translation_cache.c)
target_link_libraries(test_translation_cache PRIVATE pbtranslation_cache)
add_test(NAME translation_cache COMMAND test_translation_cache)
# Where the executor's GPU time goes, by kind of work and by shader (runtime/gpu_timing.h, PB_GPU_TIMING=1).
add_library(pbgpu_timing STATIC runtime/renderer/gpu_timing.c)
target_include_directories(pbgpu_timing PUBLIC runtime/include)
add_executable(test_gpu_timing test/test_gpu_timing.c)
target_link_libraries(test_gpu_timing PRIVATE pbgpu_timing)
add_test(NAME gpu_timing COMMAND test_gpu_timing)
# Launch progress told in order from the launch workers (runtime/launch_progress.h).
add_executable(test_launch_progress test/test_launch_progress.c)
target_include_directories(test_launch_progress PRIVATE runtime/include)
target_link_libraries(test_launch_progress PRIVATE pthread)
add_test(NAME launch_progress COMMAND test_launch_progress)
find_package(PkgConfig QUIET)
if(PkgConfig_FOUND)
    pkg_check_modules(PB_TEST_VULKAN QUIET IMPORTED_TARGET vulkan)
endif()
if(PB_TEST_VULKAN_FOUND)
    add_executable(test_gcn_compute test/test_gcn_compute.c)
    target_link_libraries(test_gcn_compute PRIVATE pbgcn_spirv PkgConfig::PB_TEST_VULKAN m)
    add_test(NAME gcn_compute COMMAND test_gcn_compute)
    add_test(NAME gcn_compute_wave64 COMMAND test_gcn_compute --wave64)
    add_test(NAME gcn_compute_structured COMMAND test_gcn_compute --structured)
    set_tests_properties(gcn_compute gcn_compute_wave64 gcn_compute_structured PROPERTIES SKIP_RETURN_CODE 77)
    # The draw executor (docs/RENDERER.md, phase 3) runs recorded calls on a Vulkan GPU.
    add_library(pbrender_executor STATIC runtime/renderer/render_executor.c)
    target_include_directories(pbrender_executor PUBLIC runtime/include)
    # The translation cache's version (runtime/translation_cache.h): a hash of every source a translation
    # depends on, made again when one of them changes, so a changed translator never reads old translations.
    set(PB_TRANSLATOR_SOURCES runtime/renderer/gcn_spirv.c runtime/renderer/spirv.c runtime/renderer/gcn_decode.c
        runtime/renderer/gcn_opcodes.inc runtime/renderer/table_snapshot.c runtime/renderer/render_executor.c
        runtime/include/runtime/gcn_spirv.h runtime/include/runtime/spirv.h runtime/include/runtime/gcn.h
        runtime/include/runtime/table_snapshot.h runtime/include/runtime/render_executor.h)
    set(PB_TRANSLATOR_HASHES "")
    foreach(source IN LISTS PB_TRANSLATOR_SOURCES)
        file(SHA256 ${PROJECT_SOURCE_DIR}/${source} source_hash)
        string(APPEND PB_TRANSLATOR_HASHES ${source_hash})
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${PROJECT_SOURCE_DIR}/${source})
    endforeach()
    string(SHA256 PB_TRANSLATOR_VERSION "${PB_TRANSLATOR_HASHES}")
    set_source_files_properties(runtime/renderer/render_executor.c PROPERTIES COMPILE_DEFINITIONS PB_TRANSLATOR_VERSION="${PB_TRANSLATOR_VERSION}")
    target_link_libraries(pbrender_executor PUBLIC pbrender_calls pbgcn_spirv pbtiling pbtranslation_cache pbgpu_timing PkgConfig::PB_TEST_VULKAN)
    add_executable(test_pixel_vm test/test_pixel_vm.c)
    target_compile_options(test_pixel_vm PRIVATE -ffp-contract=off -fno-fast-math)
    target_link_libraries(test_pixel_vm PRIVATE pbrender_executor m)
    add_test(NAME pixel_vm COMMAND test_pixel_vm)
    set_tests_properties(pixel_vm PROPERTIES TIMEOUT 120 LABELS "gpu;vulkan")
    add_executable(test_render_executor test/test_render_executor.c)
    target_link_libraries(test_render_executor PRIVATE pbrender_executor m)
    add_test(NAME render_executor COMMAND test_render_executor)
    set_tests_properties(render_executor PROPERTIES SKIP_RETURN_CODE 77)
    add_executable(test_renderer test/test_renderer.c runtime/renderer/renderer.c runtime/write_watch.c)
    target_include_directories(test_renderer PRIVATE runtime/include)
    target_link_libraries(test_renderer PRIVATE pbrender_executor m)
    add_test(NAME renderer COMMAND test_renderer)
    set_tests_properties(renderer PROPERTIES SKIP_RETURN_CODE 77)
    add_executable(test_gcn_draw test/test_gcn_draw.c)
    target_link_libraries(test_gcn_draw PRIVATE pbgcn_spirv PkgConfig::PB_TEST_VULKAN m)
    add_test(NAME gcn_draw COMMAND test_gcn_draw)
    set_tests_properties(gcn_draw PROPERTIES SKIP_RETURN_CODE 77)
endif()

add_test(NAME tools COMMAND ${Python3_EXECUTABLE} -m unittest discover -s ${PROJECT_SOURCE_DIR}/test -p "test_*.py" -v)
set_tests_properties(tools PROPERTIES ENVIRONMENT "BB_LOADER=$<TARGET_FILE:pbloader>;BB_PBBOOT=$<TARGET_FILE:pbboot>;BB_PIPELINE_CACHE=;BB_TRANSLATION_CACHE=")
add_test(NAME verify_self_test COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/verify.py --self-test)
add_test(NAME validate_functions COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/validate_functions.py)
add_test(NAME check_agnostic COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/check_agnostic.py)
add_test(NAME float_flags COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/check_float_flags.py ${CMAKE_BINARY_DIR})
# generated progress text this branch changes is current (main regenerates it: tools/progress_pr.py)
add_test(NAME progress_readme COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/progress.py --check-touched)
add_test(NAME source_files COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/source_files.py --check)
# the function list is well formed and leaves no room for a function it does not name
add_test(NAME function_bounds COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/function_bounds.py --check)

# Compiled-SDK wire validation over the loader-owned process parameters.
add_executable(test_compiled_sdk test/test_compiled_sdk.c
               runtime/syslib/table.c runtime/syslib/kernel_sdk.c)
target_include_directories(test_compiled_sdk PRIVATE runtime/include)
add_test(NAME compiled_sdk COMMAND test_compiled_sdk)
set_tests_properties(compiled_sdk PROPERTIES TIMEOUT 10)

# The CPU write watch on direct memory (runtime/write_watch.h).
add_executable(test_write_watch test/test_write_watch.c runtime/write_watch.c)
target_include_directories(test_write_watch PRIVATE runtime/include)
target_link_libraries(test_write_watch PRIVATE pthread)
add_test(NAME write_watch COMMAND test_write_watch)
set_tests_properties(write_watch PROPERTIES SKIP_RETURN_CODE 77 TIMEOUT 20)

# Direct-memory placement, backing ownership and registered provider tests.
include(cmake/HostMemoryTests.cmake)

# The table is immutable in the original image. This unit uses owned values so
# the last valid entry and a one-past access are independently observable.
add_executable(test_present_encoding_units game/render/tests/test_present_encoding_units.cpp
               game/render/present_encoding_units.cpp)
target_include_directories(test_present_encoding_units PRIVATE runtime/include)
target_compile_options(test_present_encoding_units PRIVATE
                       -ffp-contract=off -fno-fast-math)
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
    target_compile_options(test_present_encoding_units PRIVATE
                           -fsanitize=bounds -fsanitize-undefined-trap-on-error)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    target_compile_options(test_present_encoding_units PRIVATE
                           -fsanitize=bounds -fsanitize-trap=bounds)
endif()
add_test(NAME present_encoding_units COMMAND test_present_encoding_units)
# Owned per-thread module blocks and the actual TLS registry entry.
find_package(Threads REQUIRED)
add_executable(test_module_tls test/test_module_tls.c runtime/syslib/kernel_tls.c
               runtime/syslib/table.c)
target_include_directories(test_module_tls PRIVATE runtime/include)
target_link_libraries(test_module_tls PRIVATE Threads::Threads)
add_test(NAME module_tls COMMAND test_module_tls)
set_tests_properties(module_tls PROPERTIES TIMEOUT 10)
include(cmake/HostFileStatTests.cmake)

add_test(NAME module_tls_boot
         COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/test/test_module_tls_boot.py -v)
set_tests_properties(module_tls_boot PROPERTIES TIMEOUT 30
    ENVIRONMENT "BB_PBBOOT=$<TARGET_FILE:pbboot>")

# pbboot ends once it has reported, without running library teardown (test/test_boot_exit.py).
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_library(boot_exit_destructor SHARED test/boot_exit_destructor.c)
    add_test(NAME boot_exit
             COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/test/test_boot_exit.py -v)
    set_tests_properties(boot_exit PROPERTIES TIMEOUT 60
        ENVIRONMENT "BB_PBBOOT=$<TARGET_FILE:pbboot>;BB_BOOT_EXIT_FIXTURE=$<TARGET_FILE:boot_exit_destructor>")
endif()

# Full-width module arguments and proven early invalid-ID statuses.
add_executable(test_sysmodule_ids test/test_sysmodule_ids.c
               runtime/syslib/table.c runtime/syslib/kernel_sysmodule.c)
target_include_directories(test_sysmodule_ids PRIVATE runtime/include)
add_test(NAME sysmodule_ids COMMAND test_sysmodule_ids)
set_tests_properties(sysmodule_ids PROPERTIES TIMEOUT 10)

# Deliberately wrong replacements for the function families' mutation tests (tools/verify.py
# family); a test library, never loaded by the runtime. The generic mutants are in test/, the
# game-specific ones beside their system (game/<system>/tests/).
add_library(bbfamily_mutants SHARED test/family_mutants.c game/engine/tests/family_mutants.c
            game/engine/tests/scaleform_visit_dispatch_mutants.c
            game/engine/tests/debug_menu_release_mutants.c)
target_include_directories(bbfamily_mutants PRIVATE runtime/include)
target_compile_options(bbfamily_mutants PRIVATE -ffp-contract=off -fno-fast-math)

include(cmake/DarwinBootTests.cmake)
include(cmake/BootArenaTests.cmake)
include(cmake/DarwinGameGuestPointerTests.cmake)

include(cmake/GameBridgeTests.cmake)
include(cmake/ComputeThreadIdTests.cmake)
include(cmake/ComputeWaveVoteTests.cmake)
