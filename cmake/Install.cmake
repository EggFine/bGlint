include(CMakePackageConfigHelpers)
set(package_dir "${CMAKE_INSTALL_LIBDIR}/cmake/bGlint")
set_target_properties(bglint_core PROPERTIES EXPORT_NAME core)
install(TARGETS bglint_core EXPORT bGlintTargets)
install(DIRECTORY include/bglint DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(DIRECTORY shaders DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint)
if(BGLINT_CLI)
    install(TARGETS bglint bglint_ibl RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
    install(FILES tools/bglint_batch.py DESTINATION ${CMAKE_INSTALL_BINDIR})
    install(FILES THIRD_PARTY.md DESTINATION ${CMAKE_INSTALL_DATADIR}/bGlint)
endif()
configure_package_config_file(cmake/bGlintConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/bGlintConfig.cmake"
    INSTALL_DESTINATION "${package_dir}" PATH_VARS CMAKE_INSTALL_DATADIR)
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/bGlintConfigVersion.cmake"
    VERSION ${PROJECT_VERSION} COMPATIBILITY SameMinorVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/bGlintConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/bGlintConfigVersion.cmake" DESTINATION "${package_dir}")
install(EXPORT bGlintTargets NAMESPACE bGlint:: DESTINATION "${package_dir}")
