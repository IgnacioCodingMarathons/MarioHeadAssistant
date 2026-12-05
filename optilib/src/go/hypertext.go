package main

/*
#include <stdlib.h>
*/
import "C"

import (
	"strings"
	"unsafe"
)

//export mario_hypertext_normalize
func mario_hypertext_normalize(value *C.char) *C.char {
	if value == nil {
		return C.CString("")
	}
	text := strings.TrimSpace(C.GoString(value))
	if text != "" && !strings.HasPrefix(strings.ToLower(text), "<!doctype") {
		text = "<!doctype html>\n" + text
	}
	return C.CString(text)
}

//export mario_hypertext_free
func mario_hypertext_free(value *C.char) {
	if value != nil {
		C.free(unsafe.Pointer(value))
	}
}

func main() {}
