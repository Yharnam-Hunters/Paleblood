# SPDX-License-Identifier: GPL-2.0-or-later
# The game library loaded by the scaffold (BB_GAME_LIB): every .c and .cpp under game/<system>/,
# the generated hook table and the runtime. Its bbgame_init (runtime/plugin.c) installs the hooks.
file(GLOB SYSTEM_DIRS LIST_DIRECTORIES true RELATIVE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/*)
set(GAME_SOURCES)
foreach(dir ${SYSTEM_DIRS})
    if(IS_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/${dir})
        file(GLOB SRCS CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/${dir}/*.c ${CMAKE_CURRENT_SOURCE_DIR}/${dir}/*.cpp)
        list(APPEND GAME_SOURCES ${SRCS})
    endif()
endforeach()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(HOOKS_C ${CMAKE_CURRENT_BINARY_DIR}/hooks_table.c)
# Function families (docs/FAMILIES.md): their member tables feed the generated hook table too.
file(GLOB FAMILY_TABLES CONFIGURE_DEPENDS ${PROJECT_SOURCE_DIR}/symbols/families/*.csv)
set(FAMILY_ENTRIES_H ${CMAKE_CURRENT_BINARY_DIR}/verified_family_entries.h)
add_custom_command(
    OUTPUT ${HOOKS_C} ${FAMILY_ENTRIES_H}
    COMMAND ${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/gen_hooks.py
            ${CMAKE_CURRENT_SOURCE_DIR}/hooks.csv ${PROJECT_SOURCE_DIR}/symbols/functions.csv ${HOOKS_C} ${FAMILY_ENTRIES_H}
    DEPENDS ${PROJECT_SOURCE_DIR}/tools/gen_hooks.py ${PROJECT_SOURCE_DIR}/tools/families.py
            ${CMAKE_CURRENT_SOURCE_DIR}/hooks.csv ${PROJECT_SOURCE_DIR}/symbols/functions.csv
            ${PROJECT_SOURCE_DIR}/symbols/families.csv ${FAMILY_TABLES})

add_library(bbgame SHARED ${GAME_SOURCES} ${HOOKS_C} ${FAMILY_ENTRIES_H})
target_include_directories(bbgame PRIVATE ${CMAKE_CURRENT_BINARY_DIR})
target_link_libraries(bbgame PRIVATE bbrt)
# Mach-O dylibs reject unresolved symbols by default; --no-undefined is an ELF linker option.
if(NOT APPLE)
    target_link_options(bbgame PRIVATE -Wl,--no-undefined)
endif()
# Replacements reproduce the original's floating-point operations one by one: no fused
# multiply-add and none of the fast-math licences (reassociation, reciprocals, assuming no NaN);
# -fno-fast-math also overrides one that comes in through CXXFLAGS. tools/check_float_flags.py
# checks the flags every game source is built with (ctest, so CI).
target_compile_options(bbgame PRIVATE -ffp-contract=off -fno-fast-math)

# Test the canonical runtime bridge against real recorders, and with no recorders exported.
add_executable(test_color_target_observer render/tests/color_target_observer.cpp render/set_render_target.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_color_target_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_color_target_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_color_target_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME color_target_observer COMMAND test_color_target_observer)

add_executable(test_color_target_observer_absent render/tests/color_target_observer.cpp render/set_render_target.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_color_target_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_color_target_observer_absent PRIVATE PB_COLOR_OBSERVER_ABSENT=1)
target_compile_options(test_color_target_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_color_target_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME color_target_observer_absent COMMAND test_color_target_observer_absent)

# Depth observation uses separate sources so the proven color closure stays unchanged.
add_executable(test_depth_target_observer render/tests/depth_target_observer.cpp render/set_depth_render_target.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_depth_target_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_depth_target_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_depth_target_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME depth_target_observer COMMAND test_depth_target_observer)

add_executable(test_depth_target_observer_absent render/tests/depth_target_observer.cpp render/set_depth_render_target.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_depth_target_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_depth_target_observer_absent PRIVATE PB_DEPTH_OBSERVER_ABSENT=1)
target_compile_options(test_depth_target_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_depth_target_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME depth_target_observer_absent COMMAND test_depth_target_observer_absent)

# GS-mode replacement: real record, no host exports, and an enabled refusing host.
add_executable(test_gs_mode_observer render/tests/gs_mode_observer.cpp render/set_gs_mode.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_gs_mode_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_gs_mode_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_gs_mode_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME gs_mode_observer COMMAND test_gs_mode_observer)

add_executable(test_gs_mode_observer_absent render/tests/gs_mode_observer.cpp render/set_gs_mode.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_gs_mode_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_gs_mode_observer_absent PRIVATE PB_GS_OBSERVER_ABSENT=1)
target_compile_options(test_gs_mode_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_gs_mode_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME gs_mode_observer_absent COMMAND test_gs_mode_observer_absent)

add_executable(test_gs_mode_observer_failure render/tests/gs_mode_observer_failure.cpp render/set_gs_mode.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_gs_mode_observer_failure PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_options(test_gs_mode_observer_failure PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_gs_mode_observer_failure PRIVATE ${CMAKE_DL_LIBS} pthread)
set_target_properties(test_gs_mode_observer_failure PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME gs_mode_observer_failure COMMAND test_gs_mode_observer_failure)

# SET_BASE replacement: the indirect base recorded, and no host exports.
add_executable(test_set_base_observer render/tests/set_base_observer.cpp render/emit_set_base.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_set_base_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_set_base_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_set_base_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME set_base_observer COMMAND test_set_base_observer)

add_executable(test_set_base_observer_absent render/tests/set_base_observer.cpp render/emit_set_base.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_set_base_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_set_base_observer_absent PRIVATE PB_SET_BASE_OBSERVER_ABSENT=1)
target_compile_options(test_set_base_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_set_base_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME set_base_observer_absent COMMAND test_set_base_observer_absent)

# DRAW_INDIRECT replacement (and DRAW_INDEX_INDIRECT, which shares its writer): the draw recorded, and no host exports.
add_executable(test_draw_indirect_observer render/tests/draw_indirect_observer.cpp render/emit_draw_indirect.cpp
    render/emit_draw_index_indirect.cpp ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_draw_indirect_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_draw_indirect_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_draw_indirect_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME draw_indirect_observer COMMAND test_draw_indirect_observer)

add_executable(test_draw_indirect_observer_absent render/tests/draw_indirect_observer.cpp render/emit_draw_indirect.cpp
    render/emit_draw_index_indirect.cpp ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_draw_indirect_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_draw_indirect_observer_absent PRIVATE PB_DRAW_INDIRECT_OBSERVER_ABSENT=1)
target_compile_options(test_draw_indirect_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_draw_indirect_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME draw_indirect_observer_absent COMMAND test_draw_indirect_observer_absent)

# ESGS item size: real register recorder, absent host, and explicit refusal.
add_executable(test_esgs_ring_itemsize_observer render/tests/esgs_ring_itemsize_observer.cpp render/set_esgs_ring_itemsize.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_esgs_ring_itemsize_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_esgs_ring_itemsize_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_esgs_ring_itemsize_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME esgs_ring_itemsize_observer COMMAND test_esgs_ring_itemsize_observer)

add_executable(test_esgs_ring_itemsize_observer_absent render/tests/esgs_ring_itemsize_observer.cpp render/set_esgs_ring_itemsize.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_esgs_ring_itemsize_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_esgs_ring_itemsize_observer_absent PRIVATE PB_ESGS_OBSERVER_ABSENT=1)
target_compile_options(test_esgs_ring_itemsize_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_esgs_ring_itemsize_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME esgs_ring_itemsize_observer_absent COMMAND test_esgs_ring_itemsize_observer_absent)

add_executable(test_esgs_ring_itemsize_observer_failure render/tests/esgs_ring_itemsize_observer_failure.cpp render/set_esgs_ring_itemsize.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_esgs_ring_itemsize_observer_failure PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_options(test_esgs_ring_itemsize_observer_failure PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_esgs_ring_itemsize_observer_failure PRIVATE ${CMAKE_DL_LIBS} pthread)
set_target_properties(test_esgs_ring_itemsize_observer_failure PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME esgs_ring_itemsize_observer_failure COMMAND test_esgs_ring_itemsize_observer_failure)

# GS ring sizes: actual writer integration, absent exports and explicit helper boundaries.
add_executable(test_gs_ring_sizes_observer render/tests/gs_ring_sizes_observer.cpp render/set_gs_ring_sizes.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_link_libraries(test_gs_ring_sizes_observer PRIVATE pbrender_calls ${CMAKE_DL_LIBS} pthread)
target_compile_options(test_gs_ring_sizes_observer PRIVATE -ffp-contract=off -fno-fast-math)
set_target_properties(test_gs_ring_sizes_observer PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME gs_ring_sizes_observer COMMAND test_gs_ring_sizes_observer)

add_executable(test_gs_ring_sizes_observer_absent render/tests/gs_ring_sizes_observer.cpp render/set_gs_ring_sizes.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_gs_ring_sizes_observer_absent PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_definitions(test_gs_ring_sizes_observer_absent PRIVATE PB_GS_RING_OBSERVER_ABSENT=1)
target_compile_options(test_gs_ring_sizes_observer_absent PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_gs_ring_sizes_observer_absent PRIVATE ${CMAKE_DL_LIBS} pthread)
add_test(NAME gs_ring_sizes_observer_absent COMMAND test_gs_ring_sizes_observer_absent)

add_executable(test_gs_ring_sizes_observer_failure render/tests/gs_ring_sizes_observer_failure.cpp render/set_gs_ring_sizes.cpp
    ${PROJECT_SOURCE_DIR}/runtime/render_observer.c)
target_include_directories(test_gs_ring_sizes_observer_failure PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_options(test_gs_ring_sizes_observer_failure PRIVATE -ffp-contract=off -fno-fast-math)
target_link_libraries(test_gs_ring_sizes_observer_failure PRIVATE ${CMAKE_DL_LIBS} pthread)
set_target_properties(test_gs_ring_sizes_observer_failure PROPERTIES ENABLE_EXPORTS ON)
add_test(NAME gs_ring_sizes_observer_failure COMMAND test_gs_ring_sizes_observer_failure)

# The camera fixture generator and verifier contracts are checked beside their game-owned inputs.
add_test(NAME camera_update_cases
         COMMAND ${Python3_EXECUTABLE}
                 "${CMAKE_CURRENT_SOURCE_DIR}/camera/tests/test_update_cases.py")

add_test(NAME loading_tpfbnd_resource_cases
         COMMAND ${Python3_EXECUTABLE}
                 "${CMAKE_CURRENT_SOURCE_DIR}/loading/tests/test_tpfbnd_resource_cases.py")

# The compute command buffer's user-data observers, against stubs of the record.
add_executable(test_compute_user_data_observer render/tests/compute_user_data_observer.c render/observe_gpu_library.c)
target_include_directories(test_compute_user_data_observer PRIVATE ${PROJECT_SOURCE_DIR}/runtime/include)
target_compile_options(test_compute_user_data_observer PRIVATE -ffp-contract=off -fno-fast-math)
add_test(NAME compute_user_data_observer COMMAND test_compute_user_data_observer)
