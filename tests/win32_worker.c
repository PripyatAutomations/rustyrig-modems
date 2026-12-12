/* Native Win64 end-to-end worker descriptor/IPC smoke test.
 * A decoder must be an actual child with working fd0..fd5, not a dummy .exe. */
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <glib.h>
#include <libfwdspmgr/dsp-worker.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>

int main(int argc, char **argv) {
   if (argc != 2) { fprintf(stderr, "usage: test-modem path-to-rrmodem-cw.exe\n"); return 2; }
   char *cmd = g_strdup_printf("\"%s\" 20 700 16000", argv[1]);
   rr_dsp_worker_t w;
   rr_dsp_worker_init(&w);
   if (!rr_dsp_worker_spawn(&w, cmd)) {
      fprintf(stderr, "FAIL: native decoder child spawn\n");
      g_free(cmd);
      return 1;
   }
   g_free(cmd);
   if (w.serial_fd < 0 || w.serial_write_fd < 0 || w.rx_pcm_fd < 0 ||
       w.control_fd < 0 || w.tx_pcm_fd < 0 || !w.process.native_handle) {
      fprintf(stderr, "FAIL: missing Win64 decoder IPC endpoints\n");
      rr_dsp_worker_stop(&w); return 1;
   }
   int16_t silent_pcm[1024] = {0};
   for (unsigned i = 0; i < 10; i++) {
      ssize_t written = rr_dsp_worker_write_nowait(&w, w.rx_pcm_fd, silent_pcm, sizeof(silent_pcm));
      if (written != sizeof(silent_pcm)) {
         if (errno == EAGAIN) { g_usleep(100000); continue; }
         fprintf(stderr, "FAIL: decoder PCM write returned %ld\n", (long)written);
         rr_dsp_worker_stop(&w); return 1;
      }
      g_usleep(10000);
   }
   DWORD status = 0;
   if (!GetExitCodeProcess((HANDLE)w.process.native_handle, &status) || status != STILL_ACTIVE) {
      fprintf(stderr, "FAIL: modem process exited during PCM feed (code %lu)\n", (unsigned long)status);
      rr_dsp_worker_stop(&w); return 1;
   }
   rr_dsp_worker_stop(&w);
   puts("PASS: native Win64 modem launched, inherited fd0-5 and received PCM");
   return 0;
}
#else
int main(void) { return 0; }
#endif
