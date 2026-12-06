# SDK-only feature targets. Configure this directory alone against an extracted core+game SDK.
cmake_minimum_required(VERSION 3.20)
if(NOT CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  message(FATAL_ERROR "Configure plugins separately from the host using the public SDK kit")
endif()
project(sc-offline-workflows LANGUAGES CXX)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
set(SCO_SDK_INCLUDE_DIR "" CACHE PATH "Public include directory of the core + game SDK")
option(SCO_INSPECTOR_DEPENDENCY_TRACE "Emit MSVC inspector compiler dependencies" OFF)
option(SCO_NPC_DEPENDENCY_TRACE "Emit MSVC NPC compiler dependencies" OFF)
if(NOT SCO_SDK_INCLUDE_DIR)
  message(FATAL_ERROR "Set SCO_SDK_INCLUDE_DIR to the include directory of the source-built development SDK")
endif()
if(NOT EXISTS "${SCO_SDK_INCLUDE_DIR}/../SHA256SUMS")
  message(FATAL_ERROR "Use an extracted public SDK kit with its checksum inventory, not Core source headers")
endif()
foreach(header sco_api.h sc_actors.h sc_entities.h sc_spatial.h
               sc_actor_stats.h sc_game_build.h sc_gamerules.h sc_inventory.h sc_input.h sco_widgets.h)
  if(NOT EXISTS "${SCO_SDK_INCLUDE_DIR}/${header}")
    message(FATAL_ERROR "SDK public header missing: ${header}")
  endif()
endforeach()

foreach(feature npc inspector)
  add_library(sco-feature-${feature} STATIC ${feature}/${feature}.cpp)
  target_include_directories(sco-feature-${feature} PUBLIC "${SCO_SDK_INCLUDE_DIR}")
  target_compile_features(sco-feature-${feature} PUBLIC cxx_std_20)
  set_target_properties(sco-feature-${feature} PROPERTIES POSITION_INDEPENDENT_CODE ON
    CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON)
  add_library(sc-offline-${feature} MODULE ${feature}/external.cpp)
  target_link_libraries(sc-offline-${feature} PRIVATE sco-feature-${feature})
  if(APPLE)
    target_link_options(sc-offline-${feature} PRIVATE -Wl,-undefined,error)
  elseif(NOT WIN32)
    # ELF shared objects otherwise allow unresolved private host symbols.
    target_link_options(sc-offline-${feature} PRIVATE -Wl,--no-undefined)
  endif()
  set_target_properties(sc-offline-${feature} PROPERTIES PREFIX "" OUTPUT_NAME "${feature}"
    CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/test-plugins/${feature}/$<0:>"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/test-plugins/${feature}/$<0:>")
  foreach(target sco-feature-${feature} sc-offline-${feature})
    if(MSVC)
      target_compile_options(${target} PRIVATE /W4 /WX /permissive-)
      if(feature STREQUAL "inspector")
        target_compile_options(${target} PRIVATE /utf-8)
      endif()
      if((feature STREQUAL "inspector" AND SCO_INSPECTOR_DEPENDENCY_TRACE) OR
         (feature STREQUAL "npc" AND SCO_NPC_DEPENDENCY_TRACE))
        set(trace_dir "${CMAKE_BINARY_DIR}/dependencies/${target}")
        file(MAKE_DIRECTORY "${trace_dir}")
        target_compile_options(${target} PRIVATE /sourceDependencies "${trace_dir}/")
        # VS supplies CRT/Windows SDK includes outside CMake's implicit paths.
        # Capture the evaluated IncludePath at the actual compile target.
        set(trace_props "${trace_dir}/includes.props")
        file(WRITE "${trace_props}"
          "<Project xmlns=\"http://schemas.microsoft.com/developer/msbuild/2003\"><Target Name=\"WorkflowToolchainIncludes\" BeforeTargets=\"ClCompile\"><WriteLinesToFile File=\"${trace_dir}/toolchain.txt\" Lines=\"$(IncludePath)\" Overwrite=\"true\" /></Target></Project>")
        set_target_properties(${target} PROPERTIES VS_USER_PROPS "${trace_props}")
      endif()
    else()
      target_compile_options(${target} PRIVATE -Wall -Wextra -Werror)
    endif()
  endforeach()
  configure_file(${feature}/plugin.ini "${CMAKE_BINARY_DIR}/test-plugins/${feature}/plugin.ini" COPYONLY)
  # A targeted proof builds only one module; install only that feature component.
  install(TARGETS sc-offline-${feature} LIBRARY DESTINATION data/plugins/${feature}
    COMPONENT ${feature} RUNTIME DESTINATION data/plugins/${feature} COMPONENT ${feature})
  install(FILES ${feature}/plugin.ini DESTINATION data/plugins/${feature} COMPONENT ${feature})
endforeach()

# Public startup snapshots of the existing catalogs; no implicit host filesystem reads.
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/../data/plugins/picker_catalog/plugin.ini"
  DESTINATION data/plugins/picker_catalog COMPONENT picker_catalog)
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/../data/ships.txt" "${CMAKE_CURRENT_SOURCE_DIR}/../data/npcs.txt"
  DESTINATION data/plugins/picker_catalog/lists COMPONENT picker_catalog)

# The legacy source is installed only inside the independently disableable data pack.
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/../data/plugins/build_catalog/plugin.ini"
  DESTINATION data/plugins/build_catalog COMPONENT build_catalog)
install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/../data/buildables.txt"
  DESTINATION data/plugins/build_catalog/lists COMPONENT build_catalog)

# Ordinary first-party DataCore pack: no module, no reused native quantum ID.
install(DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/../data/plugins/quantum_drive"
  DESTINATION data/plugins COMPONENT quantum_drive)

option(SCO_WORKFLOW_TESTS "Build the targeted synthetic workflow tests" OFF)
set(SCO_SCUBA_HOSTD "" CACHE FILEPATH "External archive-built scuba-hostd for inspector E2E")
if(SCO_WORKFLOW_TESTS)
  enable_testing()
  if(SCO_SCUBA_HOSTD)
    if(NOT EXISTS "${SCO_SCUBA_HOSTD}")
      message(FATAL_ERROR "SCO_SCUBA_HOSTD does not exist")
    endif()
    find_program(SCO_INSPECTOR_NODE_EXECUTABLE node REQUIRED)
    add_test(NAME inspector_hostd_e2e
      COMMAND "${SCO_INSPECTOR_NODE_EXECUTABLE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/../tools/inspector_hostd_e2e.mjs"
        "${SCO_SCUBA_HOSTD}" "$<TARGET_FILE:sc-offline-inspector>"
        "${CMAKE_CURRENT_SOURCE_DIR}/inspector/plugin.ini" "${SCO_SDK_INCLUDE_DIR}/sc_input.h")
    set_tests_properties(inspector_hostd_e2e PROPERTIES TIMEOUT 150)
  endif()
endif()
option(SCO_ADDITIONAL_FEATURES "Build creative, Discord, crew, ordinary spawn and build" ON)
# Creative lives in its own repository, the external/sc-creative submodule (git submodule update --init).
set(SCO_CREATIVE_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../external/sc-creative/plugins/creative" CACHE PATH
  "Creative plugin folder inside the sc-creative checkout")
if(SCO_ADDITIONAL_FEATURES)
  if(NOT EXISTS "${SCO_CREATIVE_SOURCE_DIR}/CMakeLists.txt")
    message(FATAL_ERROR "The creative plugin is the external/sc-creative submodule; run: git submodule update --init external/sc-creative")
  endif()
  add_subdirectory("${SCO_CREATIVE_SOURCE_DIR}" creative)
  add_subdirectory(discord)
  add_subdirectory(crew)
  add_subdirectory(spawn)
  add_subdirectory(quantum)
  add_subdirectory(teleport)
  add_subdirectory(build)
  # Mining requires the public sc_mining.h contract; the host still opts in explicitly.
  option(SCO_MINING_FEATURE "Build external mining (requires newer game SDK)" OFF)
  if(SCO_MINING_FEATURE)
    add_subdirectory(mining)
  endif()
  option(SCO_LOADOUT_FEATURE "Build G6/G7 loadout consumer (requires a newer local SDK)" OFF)
  if(SCO_LOADOUT_FEATURE)
    add_subdirectory(loadout)
  endif()
endif()
option(SCO_PICKER_TEST "Build only the Vehicles/Crew/NPC widget module fixture" OFF)
if(SCO_PICKER_TEST)
  if(NOT SCO_ADDITIONAL_FEATURES)
    message(FATAL_ERROR "Picker fixture needs the external spawn and crew targets")
  endif()
  enable_testing()
  add_executable(picker-module-test ../tools/picker_workflow_test.cpp)
  target_compile_features(picker-module-test PRIVATE cxx_std_20)
  target_include_directories(picker-module-test PRIVATE "${SCO_SDK_INCLUDE_DIR}")
  target_link_libraries(picker-module-test PRIVATE ${CMAKE_DL_LIBS})
  add_dependencies(picker-module-test sc-offline-spawn sc-offline-crew sc-offline-npc)
  add_test(NAME picker-module-workflow COMMAND picker-module-test
    $<TARGET_FILE:sc-offline-spawn> $<TARGET_FILE:sc-offline-crew> $<TARGET_FILE:sc-offline-npc>)
endif()
# Ships in the release as the external contracts folder; the built-in is gone, so there is no
# duplicate built-in ID and no co-install constraint. Provider defaults are owned by Core.
option(SCO_CONTRACTS_FEATURE "Build command-first contracts consumer" ON)
if(SCO_CONTRACTS_FEATURE AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/contracts/CMakeLists.txt")
  # Proof trees configure this directory with a subset of the feature folders (check_npc_sdk.py,
  # check_inspector_sdk.py); an absent consumer is not a configure error, the way multiplayer's
  # missing optional folder isn't.
  add_subdirectory(contracts)
endif()
if(SCO_WORKFLOW_TESTS)
  enable_testing()
  add_executable(npc-workflow-test ../tools/npc_workflow_test.cpp npc/external.cpp)
  target_compile_definitions(npc-workflow-test PRIVATE NPC_EXTERNAL_TEST)
  target_link_libraries(npc-workflow-test PRIVATE sco-feature-npc)
  add_test(NAME npc-workflow COMMAND npc-workflow-test)
  add_executable(inspector-test ../tools/inspector_test.cpp inspector/external.cpp)
  target_compile_definitions(inspector-test PRIVATE INSPECTOR_EXTERNAL_TEST)
  target_link_libraries(inspector-test PRIVATE sco-feature-inspector)
  if(MSVC)
    target_compile_options(inspector-test PRIVATE /utf-8)
  endif()
  add_test(NAME inspector-workflow COMMAND inspector-test)
  foreach(feature npc inspector)
    if(feature STREQUAL "npc")
      set(test_source ../tools/npc_workflow_test.cpp)
    else()
      set(test_source ../tools/inspector_test.cpp)
    endif()
    add_executable(${feature}-module-test ${test_source})
    target_compile_features(${feature}-module-test PRIVATE cxx_std_20)
    if(MSVC AND feature STREQUAL "inspector")
      target_compile_options(${feature}-module-test PRIVATE /utf-8)
    endif()
    target_compile_definitions(${feature}-module-test PRIVATE WORKFLOW_DYNAMIC_TEST)
    target_include_directories(${feature}-module-test PRIVATE "${SCO_SDK_INCLUDE_DIR}")
    target_link_libraries(${feature}-module-test PRIVATE ${CMAKE_DL_LIBS})
    add_dependencies(${feature}-module-test sc-offline-${feature})
    add_test(NAME ${feature}-module-workflow COMMAND ${feature}-module-test $<TARGET_FILE:sc-offline-${feature}>)
  endforeach()
endif()
