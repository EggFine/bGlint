find_path(BGLINT_GLM_INCLUDE_DIR glm/glm.hpp REQUIRED)
set(engine "${BGLINT_BENGINE_ROOT}/Engine")
add_library(bglint_bengine STATIC bengine.cpp probe.cpp)
add_library(bGlint::bengine ALIAS bglint_bengine)
target_include_directories(bglint_bengine PUBLIC include "${engine}" "${BGLINT_GLM_INCLUDE_DIR}")
target_link_libraries(bglint_bengine PUBLIC bGlint::core)

if(NOT BGLINT_TESTS)
    return()
endif()

add_library(bglint_codec STATIC "${engine}/Assets/TextureCook.cpp")
target_link_libraries(bglint_codec PUBLIC bGlint::bengine Threads::Threads)
add_executable(bglint_bengine_test ../../tests/bengine.cpp)
target_link_libraries(bglint_bengine_test PRIVATE bGlint::bengine bglint_codec)
add_test(NAME bengine COMMAND bglint_bengine_test)

if(BGLINT_BENGINE_IMPORT_TESTS)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    find_path(BGLINT_STB_INCLUDE_DIR stb_image.h REQUIRED)
    find_path(BGLINT_CGLTF_INCLUDE_DIR cgltf.h REQUIRED)
    set(BGLINT_MESHOPT_ROOT "" CACHE PATH "Path to meshoptimizer sources")
    if(NOT TARGET meshoptimizer)
        if(NOT EXISTS "${BGLINT_MESHOPT_ROOT}/CMakeLists.txt")
            message(FATAL_ERROR "Set BGLINT_MESHOPT_ROOT to the meshoptimizer source directory")
        endif()
        add_subdirectory("${BGLINT_MESHOPT_ROOT}" meshoptimizer EXCLUDE_FROM_ALL)
    endif()

    # Instrument a private build-tree copy only. A changed upstream file must
    # fail loudly if the two hook locations no longer match.
    set(loader "${CMAKE_CURRENT_BINARY_DIR}/Gltf.cpp")
    add_custom_command(OUTPUT "${loader}"
        COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/hook.py"
                "${engine}/Assets/Gltf.cpp" "${loader}"
        DEPENDS hook.py "${engine}/Assets/Gltf.cpp" VERBATIM)
    add_executable(bglint_gltf ../../tests/gltf.cpp ../../cli/ktx2.cpp "${loader}"
        "${engine}/Assets/AutoLod.cpp" "${engine}/Assets/ModelCache.cpp"
        "${engine}/Assets/Decoders.cpp" "${engine}/Core/File.cpp")
    target_include_directories(bglint_gltf PRIVATE ../../cli "${BGLINT_STB_INCLUDE_DIR}"
        "${BGLINT_CGLTF_INCLUDE_DIR}")
    target_link_libraries(bglint_gltf PRIVATE bglint_codec meshoptimizer)
    target_compile_definitions(bglint_gltf PRIVATE BGLINT_VERSION="${PROJECT_VERSION}")
    set_target_properties(bglint_gltf PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}")
    add_test(NAME bengine_gltf COMMAND ${Python3_EXECUTABLE}
        "${CMAKE_CURRENT_SOURCE_DIR}/../../tests/gltf.py" $<TARGET_FILE:bglint_gltf>)
endif()
