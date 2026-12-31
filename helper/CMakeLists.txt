# SPDX-License-Identifier: GPL-3.0-or-later
# Use build.py. It finds or fetches what this needs.
cmake_minimum_required(VERSION 3.25)
project(nyalette-helper CXX)

set(KRITA_SOURCE "" CACHE PATH "Krita's source code, of exactly the installed version")
set(EXTRA_HEADERS "" CACHE STRING "Folders with the headers of Boost and Eigen, if they are not installed")
if(NOT EXISTS "${KRITA_SOURCE}/libs/image/kis_image.h")
  message(FATAL_ERROR "Set KRITA_SOURCE to the source code of the installed Krita")
endif()

# like Krita itself
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
find_package(Qt6 REQUIRED COMPONENTS Core Core5Compat Gui Widgets Xml Svg OpenGL Concurrent)

# Krita's build writes these headers. The installed Krita was built with exactly these choices.
set(made "${CMAKE_BINARY_DIR}/generated")
foreach(lib ui image command global pigment flake widgetutils widgets resources store version libkis
            metadata psdutils plugin basicflakes impex)
  string(TOUPPER "krita${lib}" big)
  file(CONFIGURE OUTPUT "${made}/krita${lib}_export.h" CONTENT
"#pragma once
#include <qglobal.h>
#define ${big}_EXPORT Q_DECL_IMPORT
#define ${big}_NO_EXPORT
#define ${big}_DEPRECATED
")
endforeach()
file(CONFIGURE OUTPUT "${made}/kritabrush_export.h" CONTENT
     "#pragma once\n#define BRUSH_EXPORT Q_DECL_IMPORT\n")
foreach(name memory-leak-tracker safe-asserts hash-table-implementation hdr updaters gsl ocio powf
             limit-long-tests)
  file(CONFIGURE OUTPUT "${made}/config-${name}.h" CONTENT "#pragma once\n")
endforeach()
file(CONFIGURE OUTPUT "${made}/KoConfig.h" CONTENT "#pragma once\n")

add_library(nyalette-helper SHARED jobs.cpp compare.cpp keep.cpp copy.cpp stroke.cpp guides.cpp
            preview.cpp save.cpp)
set_target_properties(nyalette-helper PROPERTIES PREFIX "" CXX_VISIBILITY_PRESET default)
target_compile_definitions(nyalette-helper PRIVATE USE_LOCK_FREE_HASH_TABLE)
target_compile_options(nyalette-helper PRIVATE -fno-operator-names -Wall)
target_link_options(nyalette-helper PRIVATE -Wl,--no-undefined) # better now than when Krita loads it
target_include_directories(nyalette-helper PRIVATE "${made}")
foreach(dir image image/tiles3 image/3rdparty/lock_free_map image/filter image/commands image/brushengine
            image/floodfill image/layerstyles command global pigment pigment/resources flake flake/commands
            flake/tools impex ui ui/tool ui/tool/strokes ui/canvas ui/utils ui/nodes ui/kisexiv2 widgetutils
            widgetutils/xmlgui widgets resources store version libkis metadata psdutils plugin basicflakes)
  target_include_directories(nyalette-helper SYSTEM PRIVATE "${KRITA_SOURCE}/libs/${dir}")
endforeach()
foreach(dir KI18n KConfig KConfigCore KConfigGui KCoreAddons KWidgetsAddons KCompletion)
  target_include_directories(nyalette-helper SYSTEM PRIVATE "/usr/include/KF6/${dir}")
endforeach()
target_include_directories(nyalette-helper SYSTEM PRIVATE /usr/include/Imath ${EXTRA_HEADERS})
target_link_libraries(nyalette-helper PRIVATE
  Qt6::Core Qt6::Core5Compat Qt6::Gui Qt6::Widgets Qt6::Xml Qt6::Svg Qt6::OpenGL Qt6::Concurrent
  kritaui kritaimage kritacommand kritaflake kritaglobal kritalibkis kritaresources kritapigment
  kritawidgetutils KF6I18n KF6ConfigCore)
