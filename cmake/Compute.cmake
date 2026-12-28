find_package(Vulkan REQUIRED)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
find_program(BGLINT_GLSLANG NAMES glslangValidator glslang HINTS "$ENV{VULKAN_SDK}/Bin" REQUIRED)
set(embedded "${CMAKE_CURRENT_BINARY_DIR}/bake_spv.inc")
add_custom_command(OUTPUT "${embedded}"
    COMMAND "${BGLINT_GLSLANG}" -V "-I${CMAKE_CURRENT_SOURCE_DIR}/shaders"
        -o "${CMAKE_CURRENT_BINARY_DIR}/bake.spv" "${CMAKE_CURRENT_SOURCE_DIR}/gpu/bake.comp"
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/gpu/embed.py"
        "${CMAKE_CURRENT_BINARY_DIR}/bake.spv" "${embedded}"
    DEPENDS gpu/bake.comp gpu/embed.py shaders/bglint.glsl VERBATIM)
add_library(bglint_vulkan STATIC gpu/vulkan.cpp "${embedded}")
add_library(bGlint::vulkan ALIAS bglint_vulkan)
target_include_directories(bglint_vulkan PRIVATE src "${CMAKE_CURRENT_BINARY_DIR}")
target_link_libraries(bglint_vulkan PUBLIC bGlint::core PRIVATE Vulkan::Vulkan)
set_target_properties(bglint_vulkan PROPERTIES EXPORT_NAME vulkan)
if(BGLINT_CLI)
    add_executable(bglint_vk cli/compute.cpp cli/png.cpp cli/ktx2.cpp)
    target_link_libraries(bglint_vk PRIVATE bGlint::vulkan bglint_png)
    target_compile_definitions(bglint_vk PRIVATE BGLINT_VERSION="${PROJECT_VERSION}")
endif()
if(BGLINT_TESTS)
    add_executable(bglint_vk_tests tests/vulkan.cpp)
    target_link_libraries(bglint_vk_tests PRIVATE bGlint::vulkan)
    add_test(NAME vulkan COMMAND bglint_vk_tests)
endif()
