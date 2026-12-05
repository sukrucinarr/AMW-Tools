# Name:        check_xboxrecomp.cmake
# Description: checks that the xboxrecomp clone is the one xboxrecomp.txt names, with nothing changed in it
# Version:     0.1.0
# Created:     30-11-2026
# Modified:    30-11-2026
# Author:      Sebastian Toyos
#
# CMakeLists.txt includes it, which checks the clone as the build is configured, and runs it again each time
# it builds, since a checkout of another version in between configures nothing:
#
#     cmake -DXBOXRECOMP_DIR=<clone> -DXBOXRECOMP_PIN=<xboxrecomp.txt> -P cmake/check_xboxrecomp.cmake

file(STRINGS "${XBOXRECOMP_PIN}" _line REGEX "^version ")
string(REGEX REPLACE "^version +" "" _version "${_line}")
file(STRINGS "${XBOXRECOMP_PIN}" _line REGEX "^commit ")
string(REGEX REPLACE "^commit +" "" _commit "${_line}")

# (a folder that is no clone, inside another repository, would give that repository's commit)
execute_process(COMMAND git -C "${XBOXRECOMP_DIR}" rev-parse --show-prefix HEAD
    OUTPUT_VARIABLE _found ERROR_VARIABLE _error RESULT_VARIABLE _failed
    OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_STRIP_TRAILING_WHITESPACE)
string(STRIP "${_found}" _found)
set(_problem "")
if(NOT _failed EQUAL 0)
    set(_problem "its version cannot be told: it has to be a git clone (${_error})")
elseif(NOT _found STREQUAL _commit)
    set(_problem "it is at ${_found}")
else()
    execute_process(COMMAND git -C "${XBOXRECOMP_DIR}" status --porcelain --untracked-files=no
        OUTPUT_VARIABLE _changed OUTPUT_STRIP_TRAILING_WHITESPACE)
    if(NOT _changed STREQUAL "")
        set(_problem "it has changes:\n${_changed}")
    endif()
endif()

if(NOT _problem STREQUAL "")
    message(FATAL_ERROR "This project is built with xboxrecomp ${_version} (${_commit}) unchanged, and "
        "${XBOXRECOMP_DIR} is not that: ${_problem}\n"
        "To get it:\n"
        "    git -C \"${XBOXRECOMP_DIR}\" fetch --tags\n"
        "    git -C \"${XBOXRECOMP_DIR}\" checkout ${_commit}\n"
        "To try another one all the same, configure with -DROBOTECH_ANY_XBOXRECOMP=ON.")
endif()
