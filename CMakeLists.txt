cmake_minimum_required(VERSION 3.24)
project(GlintBake VERSION 0.1.0 LANGUAGES CXX)

option(GLINTBAKE_CLI "Build the PNG to KTX2 command line tool" ${PROJECT_IS_TOP_LEVEL})
option(GLINTBAKE_BENCH "Build the angular response benchmark" ${PROJECT_IS_TOP_LEVEL})
option(GLINTBAKE_TESTS "Build tests" ${PROJECT_IS_TOP_LEVEL})

find_package(Threads REQUIRED)
add_library(glintbake_core src/bake.cpp)
add_library(GlintBake::core ALIAS glintbake_core)
target_include_directories(glintbake_core PUBLIC include)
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
    add_executable(glintbake cli/main.cpp cli/ktx2.cpp)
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
    if(GLINTBAKE_BENCH)
        add_test(NAME response COMMAND glintbake_bench --check)
    endif()
    if(GLINTBAKE_CLI)
        find_package(Python3 REQUIRED COMPONENTS Interpreter)
        add_test(NAME cli COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/tests/cli.py $<TARGET_FILE:glintbake>)
    endif()
endif()

# The engine and GLM are local opt-in test inputs, never core dependencies.
set(GLINTBAKE_BENGINE_ROOT "" CACHE PATH "Path to a bEngine checkout for its optional CPU codec test")
if(GLINTBAKE_TESTS AND GLINTBAKE_BENGINE_ROOT)
    find_path(GLINTBAKE_GLM_INCLUDE_DIR glm/glm.hpp REQUIRED)
    add_executable(glintbake_bengine_test tests/bengine.cpp
        "${GLINTBAKE_BENGINE_ROOT}/Engine/Assets/TextureCook.cpp")
    target_include_directories(glintbake_bengine_test PRIVATE
        "${GLINTBAKE_BENGINE_ROOT}/Engine" "${GLINTBAKE_GLM_INCLUDE_DIR}")
    target_link_libraries(glintbake_bengine_test PRIVATE GlintBake::core Threads::Threads)
    add_test(NAME bengine COMMAND glintbake_bengine_test)
endif()
