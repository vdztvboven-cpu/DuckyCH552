#!/bin/bash
# Ash-compatible sdcc wrapper for ch55xduino on Windows (busybox ash).
# Based on upstream DeqingSun/ch55xduino wrapper/sdcc.sh - arrays removed.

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

if [ "$MARK" = "re12" ]; then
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
				if [ "$arg" = "-MF" ] || [ "$arg" = "-MMD" ]; then
					skip_next=1
				fi
				continue
				;;
		esac
		printf '%s\n' "$arg" >> "$_tmp_args"
	done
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
fi

exit ${ERR:-1}
