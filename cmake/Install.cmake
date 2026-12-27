include(CMakePackageConfigHelpers)
set(package_dir "${CMAKE_INSTALL_LIBDIR}/cmake/GlintBake")
set_target_properties(glintbake_core PROPERTIES EXPORT_NAME core)
install(TARGETS glintbake_core EXPORT GlintBakeTargets)
install(DIRECTORY include/glintbake DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(DIRECTORY shaders DESTINATION ${CMAKE_INSTALL_DATADIR}/GlintBake)
if(GLINTBAKE_CLI)
    install(TARGETS glintbake RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
    install(FILES THIRD_PARTY.md DESTINATION ${CMAKE_INSTALL_DATADIR}/GlintBake)
endif()
configure_package_config_file(cmake/GlintBakeConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/GlintBakeConfig.cmake"
    INSTALL_DESTINATION "${package_dir}" PATH_VARS CMAKE_INSTALL_DATADIR)
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/GlintBakeConfigVersion.cmake"
    VERSION ${PROJECT_VERSION} COMPATIBILITY SameMinorVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/GlintBakeConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/GlintBakeConfigVersion.cmake" DESTINATION "${package_dir}")
install(EXPORT GlintBakeTargets NAMESPACE GlintBake:: DESTINATION "${package_dir}")
