; Name:        penter.asm
; Description: the call the compiler puts at the start of each function it builds with /Gh: marks that it ran
; Version:     0.1.0
; Created:     30-11-2026
; Modified:    30-11-2026
; Author:      Sebastian Toyos
;
; The return address says which function called it: each has one such call. The mark is the byte of
; function_marks (function_marks.c) as far from its start as that address is from the image's, so there is
; nothing to look up, and nothing to share between threads but a byte that only ever becomes 1.
;
; It has to leave every register and the flags as they were, and not only the ones a call keeps. The call
; comes after the function's prologue, with its arguments, and at times a value of its own, in registers a
; call may change; and the compiler knows which of those each function it sees leaves alone, and goes on
; using them over a call of it. So it takes RAX alone, and gives it back, and has no instruction that
; changes the flags. It does not touch the XMM registers and needs no alignment of the stack, which is not
; the same in a function with a frame and in one without.

EXTERN function_marks:BYTE
PUBLIC _penter

.code

_penter PROC FRAME
    push    rax
    .allocstack 8
    .endprolog
    mov     rax, QWORD PTR [rsp + 8]
    ; the image's base + function_marks' offset in it + (the return address - the image's base)
    mov     BYTE PTR [rax + IMAGEREL function_marks], 1
    pop     rax
    ret
_penter ENDP

END
