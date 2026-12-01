#!/bin/bash
# Ash-compatible sdcc wrapper for ch55xduino on Windows (busybox ash).
# Based on upstream DeqingSun/ch55xduino wrapper/sdcc.sh — arrays removed.

VERBOSE=0
USE_COLOR=0
if [ "$1" = "-v" ]; then
	VERBOSE=1
	shift
elif [ "$1" = "-vv" ]; then
	VERBOSE=2
	set -x
	shift
fi

if [ $USE_COLOR -gt 0 ]; then
	CYAN='\033[0;36m'
	GREEN='\033[0;32m'
	OFF='\033[0m'
else
	CYAN=''
	GREEN=''
	OFF=''
fi

if ! command -v cp > /dev/null 2>&1; then
	cd "${0%/wrapper/*}"
	PATH=$(pwd)/win:$PATH
fi

if [ $VERBOSE -gt 0 ]; then
	>&2 echo -ne "${CYAN}"
	>&2 echo -n  "$@"
	>&2 echo -e  "${OFF}"
fi

SDCC=$1
SRC=$2
OBJ=$3
REL=${OBJ%.o}.rel
MARK=$4
shift 4

if [ $VERBOSE -gt 0 ]; then
	>&2 echo -ne "${GREEN}Mark $MARK:${OFF}"
	>&2 echo "$SDCC" "$@" "$SRC" -o "$OBJ"
fi

# Preprocessor runs (library detection / prototypes). Ash-compatible (no arrays).
if [ "$MARK" = "re12" ]; then
	# Rebuild "$@": drop -c / -MMD / -MF and the following argument when needed.
	# Busybox ash has no bash arrays; use a temp file list.
	_tmp_args=$(mktemp 2>/dev/null || echo /tmp/sdcc_args_$$)
	: > "$_tmp_args"
	skip_next=0
	for arg in "$@"; do
		if [ "$skip_next" -eq 1 ]; then
			skip_next=0
			continue
		fi
		case "$arg" in
			-c|-MMD|-MF)
				# -c takes no extra arg in this filter path; -MMD/-MF may take a path
				if [ "$arg" = "-MF" ] || [ "$arg" = "-MMD" ]; then
					skip_next=1
				fi
				continue
				;;
		esac
		# store as length-prefixed isn't needed; use newline (paths shouldn't have newlines)
		printf '%s\n' "$arg" >> "$_tmp_args"
	done

	# shellcheck disable=SC2046
	set --
	while IFS= read -r line || [ -n "$line" ]; do
		set -- "$@" "$line"
	done < "$_tmp_args"
	rm -f "$_tmp_args"

	case "$SRC" in
		*.cpp.merged)
			"$SDCC" "$@" -x c "$SRC" -o "$OBJ"
			exit $?
			;;
		*.cpp)
			"$SDCC" "$@" -x c --include dummy_variable_main.h "$SRC" -o "$OBJ"
			exit $?
			;;
		*.c)
			"$SDCC" "$@" "$SRC" -o "$OBJ"
			exit $?
			;;
	esac
	exit 1
fi

case "$SRC" in
	*.cpp.merged|*.cpp)
		"$SDCC" "$@" -x c --include dummy_variable_main.h "$SRC" -o "$OBJ"
		ERR=$?
		;;
	*.c)
		"$SDCC" "$@" "$SRC" -o "$OBJ"
		ERR=$?
		;;
	*)
		ERR=1
		;;
esac

# Copy .o -> .rel when needed (ash-friendly test)
case "$OBJ" in
	*.o)
		cp -a "${OBJ}" "${REL}" 2>/dev/null || true
		;;
esac

if [ -f "${REL}" ]; then
	CSEG_STR=$(grep -o 'A CSEG size [0-9A-Fa-f]\+' "${REL}" 2>/dev/null | head -1)
	if [ -n "$CSEG_STR" ]; then
		CSEG_HEX_VAL=$(echo "$CSEG_STR" | awk '{print $NF}')
		CSEG_DEC_VAL=$(printf '%d' "0x${CSEG_HEX_VAL}" 2>/dev/null || echo 0)
		if [ $((CSEG_DEC_VAL % 2)) -eq 1 ]; then
			CSEG_ADDED_HEX_VAL=$(printf '%X' $((CSEG_DEC_VAL + 1)))
			sed -i'' -e "s/${CSEG_STR}/A CSEG size ${CSEG_ADDED_HEX_VAL}/g" "${REL}" 2>/dev/null || \
			sed -i -e "s/${CSEG_STR}/A CSEG size ${CSEG_ADDED_HEX_VAL}/g" "${REL}" 2>/dev/null || true
		fi
	fi
	GSINIT_STR=$(grep -o 'A GSINIT size [0-9A-Fa-f]\+' "${REL}" 2>/dev/null | head -1)
	if [ -n "$GSINIT_STR" ]; then
		GSINIT_HEX_VAL=$(echo "$GSINIT_STR" | awk '{print $NF}')
		GSINIT_DEC_VAL=$(printf '%d' "0x${GSINIT_HEX_VAL}" 2>/dev/null || echo 0)
		if [ $((GSINIT_DEC_VAL % 2)) -eq 1 ]; then
			GSINIT_ADDED_HEX_VAL=$(printf '%X' $((GSINIT_DEC_VAL + 1)))
			sed -i'' -e "s/${GSINIT_STR}/A GSINIT size ${GSINIT_ADDED_HEX_VAL}/g" "${REL}" 2>/dev/null || \
			sed -i -e "s/${GSINIT_STR}/A GSINIT size ${GSINIT_ADDED_HEX_VAL}/g" "${REL}" 2>/dev/null || true
		fi
	fi
	case "${REL}" in
		*main.c*)
			sed -i'' -e "s/A GSFINAL size 3/A GSFINAL size 4/g" "${REL}" 2>/dev/null || \
			sed -i -e "s/A GSFINAL size 3/A GSFINAL size 4/g" "${REL}" 2>/dev/null || true
			;;
	esac
fi

exit ${ERR:-1}
