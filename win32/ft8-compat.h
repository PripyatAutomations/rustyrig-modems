/* Force-included only when building the pinned MIT ft8_lib on UCRT64.
 * MinGW's feature macros do not expose POSIX stpcpy consistently. */
#ifndef RR_FT8_WIN32_COMPAT_H
#define RR_FT8_WIN32_COMPAT_H
#ifdef _WIN32
#include <string.h>
static inline char *rr_ft8_stpcpy(char *dst, const char *src) {
   size_t n = strlen(src);
   memcpy(dst, src, n + 1);
   return dst + n;
}
#define stpcpy rr_ft8_stpcpy
#endif
#endif
