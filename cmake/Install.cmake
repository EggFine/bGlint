include(CMakePackageConfigHelpers)
set(package_dir "${CMAKE_INSTALL_LIBDIR}/cmake/bGlint")
set_target_properties(bglint_core PROPERTIES EXPORT_NAME core)
install(TARGETS bglint_core EXPORT bGlintTargets)
if(BGLINT_VULKAN)
    install(TARGETS bglint_vulkan EXPORT bGlintTargets)
    if(BGLINT_CLI)
        install(TARGETS bglint_vk RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
    endif()
endif()
install(DIRECTORY include/bglint DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/generated/bglint/version.hpp"
    DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/bglint)
install(FILES README.md README.zh-CN.md THIRD_PARTY.md DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint)
if(BGLINT_BENCH)
    install(TARGETS bglint_bench RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
endif()
install(DIRECTORY shaders DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint)
install(DIRECTORY examples/minimal DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint/examples)
if(BGLINT_CLI)
    install(TARGETS bglint bglint_ibl RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
    install(FILES tools/runtime.py tools/runtime.html tools/runtime.js
            DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint/tools)
    install(FILES tools/bglint_batch.py tools/bglint_verify.py tools/bglint_review.py tools/bglint_blender.py tools/bglint_trial.py DESTINATION ${CMAKE_INSTALL_BINDIR})
    install(DIRECTORY examples DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint
        FILES_MATCHING PATTERN "*.png" PATTERN "batch.json" PATTERN "motion.json" PATTERN "verify.json" PATTERN "device-controls.json")
endif()
configure_package_config_file(cmake/bGlintConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/bGlintConfig.cmake"
    INSTALL_DESTINATION "${package_dir}" PATH_VARS CMAKE_INSTALL_DATADIR)
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/bGlintConfigVersion.cmake"
    VERSION ${PROJECT_VERSION} COMPATIBILITY SameMajorVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/bGlintConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/bGlintConfigVersion.cmake" DESTINATION "${package_dir}")
install(EXPORT bGlintTargets NAMESPACE bGlint:: DESTINATION "${package_dir}")
