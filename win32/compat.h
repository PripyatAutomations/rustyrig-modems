/* Native UCRT64 modem worker compatibility. Never build with the MSYS runtime. */
#ifndef RRMODEM_WIN32_COMPAT_H
#define RRMODEM_WIN32_COMPAT_H
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/types.h>
#ifndef SIGPIPE
#define SIGPIPE 13
#endif
/* UCRT's inherited CRT descriptor table is created by subproc_spawn_fds().
 * Force byte-exact PCM on fd4 and raw decoder output on stdout. */
static void __attribute__((constructor)) rrmodem_win32_binary_fds(void) {
   for (int fd = 0; fd <= 5; fd++)
      if (_get_osfhandle(fd) != -1 && _get_osfhandle(fd) != -2)
         (void)_setmode(fd, _O_BINARY);
}
#define read _read
#define write _write
/* Nonblocking F_SETFL has no equivalent for anonymous CRT pipes.
 * The host polls read readiness separately and feeds bounded PCM frames. */
#define fcntl(fd,cmd,...) (-1)
#endif
#endif
