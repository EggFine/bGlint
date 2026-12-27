find_path(GLINTBAKE_GLM_INCLUDE_DIR glm/glm.hpp REQUIRED)
set(engine "${GLINTBAKE_BENGINE_ROOT}/Engine")
add_library(glintbake_bengine STATIC bengine.cpp probe.cpp)
add_library(GlintBake::bengine ALIAS glintbake_bengine)
target_include_directories(glintbake_bengine PUBLIC include "${engine}" "${GLINTBAKE_GLM_INCLUDE_DIR}")
target_link_libraries(glintbake_bengine PUBLIC GlintBake::core)

if(NOT GLINTBAKE_TESTS)
    return()
endif()

add_library(glintbake_codec STATIC "${engine}/Assets/TextureCook.cpp")
target_link_libraries(glintbake_codec PUBLIC GlintBake::bengine Threads::Threads)
add_executable(glintbake_bengine_test ../../tests/bengine.cpp)
target_link_libraries(glintbake_bengine_test PRIVATE GlintBake::bengine glintbake_codec)
add_test(NAME bengine COMMAND glintbake_bengine_test)

if(GLINTBAKE_BENGINE_IMPORT_TESTS)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    find_path(GLINTBAKE_STB_INCLUDE_DIR stb_image.h REQUIRED)
    find_path(GLINTBAKE_CGLTF_INCLUDE_DIR cgltf.h REQUIRED)
    set(GLINTBAKE_MESHOPT_ROOT "" CACHE PATH "Path to meshoptimizer sources")
    if(NOT TARGET meshoptimizer)
        if(NOT EXISTS "${GLINTBAKE_MESHOPT_ROOT}/CMakeLists.txt")
            message(FATAL_ERROR "Set GLINTBAKE_MESHOPT_ROOT to the meshoptimizer source directory")
        endif()
        add_subdirectory("${GLINTBAKE_MESHOPT_ROOT}" meshoptimizer EXCLUDE_FROM_ALL)
    endif()

    # Instrument a private build-tree copy only. A changed upstream file must
    # fail loudly if the two hook locations no longer match.
    set(loader "${CMAKE_CURRENT_BINARY_DIR}/Gltf.cpp")
    add_custom_command(OUTPUT "${loader}"
        COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/hook.py"
                "${engine}/Assets/Gltf.cpp" "${loader}"
        DEPENDS hook.py "${engine}/Assets/Gltf.cpp" VERBATIM)
    add_executable(glintbake_gltf ../../tests/gltf.cpp ../../cli/ktx2.cpp "${loader}"
        "${engine}/Assets/AutoLod.cpp" "${engine}/Assets/ModelCache.cpp"
        "${engine}/Assets/Decoders.cpp" "${engine}/Core/File.cpp")
    target_include_directories(glintbake_gltf PRIVATE ../../cli "${GLINTBAKE_STB_INCLUDE_DIR}"
        "${GLINTBAKE_CGLTF_INCLUDE_DIR}")
    target_link_libraries(glintbake_gltf PRIVATE glintbake_codec meshoptimizer)
    target_compile_definitions(glintbake_gltf PRIVATE GLINTBAKE_VERSION="${PROJECT_VERSION}")
    set_target_properties(glintbake_gltf PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${PROJECT_BINARY_DIR}")
    add_test(NAME bengine_gltf COMMAND ${Python3_EXECUTABLE}
        "${CMAKE_CURRENT_SOURCE_DIR}/../../tests/gltf.py" $<TARGET_FILE:glintbake_gltf>)
endif()
