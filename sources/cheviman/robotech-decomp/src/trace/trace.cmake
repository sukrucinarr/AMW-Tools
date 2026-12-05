# Name:        trace.cmake
# Description: builds the game so that it records which of its functions run (tools/function_runs.py)
# Version:     0.1.0
# Created:     30-11-2026
# Modified:    30-11-2026
# Author:      Sebastian Toyos
#
# CMakeLists.txt includes it when ROBOTECH_TRACE_FUNCTIONS is on, which is for a build folder of its own:
#
#     cmake -S . -B build/ronda2/trace/cmake -G "Visual Studio 18 2026" -A x64 -DROBOTECH_TRACE_FUNCTIONS=ON
#     cmake --build build/ronda2/trace/cmake --config Release --target robotech_battlecry
#
# No C of the game changes. MSVC's /Gh puts a call of _penter (src/trace/penter.asm) at the start of every
# function of the files that have the game's: the decompiled C, the C written by hand, the recompiled C and
# the two that stand in the place of some of them. So as not to lose or mix up any:
#   - /Ob1: only what is declared inline is put in its caller (x86.h's and decomp.h's helpers, none of them
#     a function of the game). With /Ob2, as in the normal build, the small ones of the game would be too.
#   - /Od, for all but the recompiled C: with /O2 the compiler leaves out a call to a function it can see
#     when that has no effect and its result is not used, whatever /Ob says. A recompiled function always
#     has one, on the guest's registers, so that C keeps /O2.
#   - NOICF: the linker keeps apart the functions whose code is the same, which it would make into one.
#   - NOREF: and those nothing calls, so that a function that is not in the map is a fault to look at.
# The map has the names of the static ones as well. function_runs.py checks all of it in the executable.
if(NOT MSVC OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "ROBOTECH_TRACE_FUNCTIONS needs Visual Studio's compiler for x64: it is its /Gh")
endif()
enable_language(ASM_MASM)

set_property(SOURCE ${GAME_HAND_SOURCES} ${DECOMPILED_SOURCES} src/recomp_manual.c src/port_fixes.c
    APPEND PROPERTY COMPILE_OPTIONS /Gh /Od /Ob1)
set_property(SOURCE ${RECOMP_GEN_SOURCES} APPEND PROPERTY COMPILE_OPTIONS /Gh /Ob1)

target_sources(${PROJECT_NAME} PRIVATE
    "${CMAKE_CURRENT_LIST_DIR}/function_marks.c"
    "${CMAKE_CURRENT_LIST_DIR}/penter.asm")
target_link_options(${PROJECT_NAME} PRIVATE /MAP /OPT:NOREF /OPT:NOICF)
