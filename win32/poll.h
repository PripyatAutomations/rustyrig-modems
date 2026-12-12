/* Minimal fd4 pipe poll for native MinGW/UCRT decoder workers.
 * A CRT pipe is a Windows HANDLE, not a Winsock SOCKET. */
#ifndef RRMODEM_WIN32_POLL_H
#define RRMODEM_WIN32_POLL_H
#include <windows.h>
#include <io.h>
#include <errno.h>
#include <stdint.h>
typedef unsigned long nfds_t;
struct pollfd { int fd; short events, revents; };
#define POLLIN 0x0001
#define POLLOUT 0x0004
#define POLLERR 0x0008
#define POLLHUP 0x0010
#define POLLNVAL 0x0020
static inline int rrmodem_pipe_poll(struct pollfd *fds, nfds_t count, int timeout_ms) {
   DWORD started = GetTickCount();
   for (;;) {
      int count_ready = 0;
      for (nfds_t i = 0; i < count; i++) {
         fds[i].revents = 0;
         if (fds[i].fd < 0) continue;
         intptr_t native = _get_osfhandle(fds[i].fd);
         if (native == -1 || native == -2) { fds[i].revents = POLLERR; count_ready++; continue; }
         DWORD available = 0;
         if (!PeekNamedPipe((HANDLE)native, NULL, 0, NULL, &available, NULL)) {
            DWORD err = GetLastError();
            fds[i].revents = err == ERROR_BROKEN_PIPE ? POLLHUP : POLLERR;
         } else if (available && (fds[i].events & POLLIN)) {
            fds[i].revents = POLLIN;
         }
         if (fds[i].revents) count_ready++;
      }
      if (count_ready || timeout_ms == 0 ||
          (timeout_ms > 0 && (DWORD)(GetTickCount() - started) >= (DWORD)timeout_ms)) return count_ready;
      Sleep(10);
   }
}
#define poll rrmodem_pipe_poll
#endif
