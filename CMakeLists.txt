cmake_minimum_required(VERSION 3.24)
project(GlintBake VERSION 0.4.0 LANGUAGES CXX)

option(GLINTBAKE_CLI "Build the PNG to KTX2 command line tool" ${PROJECT_IS_TOP_LEVEL})
option(GLINTBAKE_BENCH "Build the angular response benchmark" ${PROJECT_IS_TOP_LEVEL})
option(GLINTBAKE_TESTS "Build tests" ${PROJECT_IS_TOP_LEVEL})

include(GNUInstallDirs)
find_package(Threads REQUIRED)
add_library(glintbake_core src/bake.cpp src/dual.cpp src/adaptive.cpp src/refine.cpp)
add_library(GlintBake::core ALIAS glintbake_core)
target_include_directories(glintbake_core PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)
target_compile_features(glintbake_core PUBLIC cxx_std_23)
target_link_libraries(glintbake_core PRIVATE Threads::Threads)

if(GLINTBAKE_CLI)
    include(FetchContent)
    FetchContent_Declare(glintbake_lodepng
        URL https://codeload.github.com/lvandeve/lodepng/tar.gz/e0ef5da96da641549292b5087f085d358c62f3bf
        URL_HASH SHA256=752dcf98805141a75786d4ce9721079b50a29ebdc62aaa3899797483f37360b9
        DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
    FetchContent_MakeAvailable(glintbake_lodepng)
    add_library(glintbake_png STATIC ${glintbake_lodepng_SOURCE_DIR}/lodepng.cpp)
    target_include_directories(glintbake_png SYSTEM PUBLIC ${glintbake_lodepng_SOURCE_DIR})
    target_compile_definitions(glintbake_png PUBLIC LODEPNG_NO_COMPILE_ENCODER)
    add_executable(glintbake cli/main.cpp cli/ktx2.cpp cli/png.cpp)
    target_link_libraries(glintbake PRIVATE GlintBake::core glintbake_png)
    target_compile_definitions(glintbake PRIVATE GLINTBAKE_VERSION="${PROJECT_VERSION}")
endif()

if(GLINTBAKE_BENCH)
    add_executable(glintbake_bench bench/response.cpp)
    target_link_libraries(glintbake_bench PRIVATE GlintBake::core)
endif()

if(GLINTBAKE_TESTS)
    enable_testing()
    add_executable(glintbake_tests tests/core.cpp)
    target_link_libraries(glintbake_tests PRIVATE GlintBake::core)
    add_test(NAME core COMMAND glintbake_tests)
    add_executable(glintbake_dual_tests tests/dual.cpp)
    target_link_libraries(glintbake_dual_tests PRIVATE GlintBake::core)
    add_test(NAME dual COMMAND glintbake_dual_tests)
    add_executable(glintbake_adaptive_tests tests/adaptive.cpp)
    target_include_directories(glintbake_adaptive_tests PRIVATE src)
    target_link_libraries(glintbake_adaptive_tests PRIVATE GlintBake::core)
    add_test(NAME adaptive COMMAND glintbake_adaptive_tests)
    find_program(GLINTBAKE_GLSLANG NAMES glslangValidator glslang)
    if(GLINTBAKE_GLSLANG)
        add_test(NAME glsl COMMAND ${GLINTBAKE_GLSLANG} -V -I${CMAKE_CURRENT_SOURCE_DIR}/shaders
            -o glint.glsl.spv ${CMAKE_CURRENT_SOURCE_DIR}/tests/shaders/load.frag)
        add_test(NAME hlsl COMMAND ${GLINTBAKE_GLSLANG} -V -D -e main -I${CMAKE_CURRENT_SOURCE_DIR}/shaders
            -o glint.hlsl.spv ${CMAKE_CURRENT_SOURCE_DIR}/tests/shaders/load.frag.hlsl)
    endif()
    if(GLINTBAKE_BENCH)
        add_test(NAME response COMMAND glintbake_bench --check)
    endif()
    if(GLINTBAKE_CLI)
        find_package(Python3 REQUIRED COMPONENTS Interpreter)
        add_test(NAME cli COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/tests/cli.py $<TARGET_FILE:glintbake>)
    endif()
endif()

# The engine is a local opt-in dependency, never linked into the core or CLI.
set(GLINTBAKE_BENGINE_ROOT "" CACHE PATH "Path to a bEngine checkout")
option(GLINTBAKE_BENGINE_IMPORT_TESTS "Build the bEngine glTF integration tests" OFF)
if(GLINTBAKE_BENGINE_IMPORT_TESTS AND NOT GLINTBAKE_TESTS)
    message(FATAL_ERROR "The glTF tests require GLINTBAKE_TESTS=ON")
endif()
if(GLINTBAKE_BENGINE_ROOT)
    add_subdirectory(integrations/bengine)
elseif(GLINTBAKE_BENGINE_IMPORT_TESTS)
    message(FATAL_ERROR "The glTF tests require GLINTBAKE_BENGINE_ROOT")
endif()

if(PROJECT_IS_TOP_LEVEL)
    include(cmake/Install.cmake)
endif()
