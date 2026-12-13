// SPDX-License-Identifier: GPL-2.0-only
// Native ACARS receive adapter. FD4=48 kHz PCM16LE mono; FD1=bounded JSONL.
// acarsdec is a separately installed external decoder. No radio/PTT or TX.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;
enum { PCM_CHUNK=16384, MAX_LINE=384 };
typedef struct {
   char data[MAX_LINE+1];
   size_t used;
   bool overflow;
} linebuf_t;

static void decoded(linebuf_t *b) {
   if (b->overflow || !b->used) goto clear;
   size_t start=0, end=b->used;
   while (start<end && (b->data[start]==' ' || b->data[start]=='\t' || b->data[start]=='\r')) start++;
   while (end>start && (b->data[end-1]==' ' || b->data[end-1]=='\t' || b->data[end-1]=='\r')) end--;
   if (end>start) {
      static const char hex[]="0123456789abcdef";
      char out[6*MAX_LINE+96];
      size_t at=0;
      const char *prefix="{\"type\":\"acars.decode\",\"mode\":\"ACARS\",\"text\":\"";
      size_t plen=strlen(prefix);
      memcpy(out,prefix,plen); at=plen;
      for (size_t i=start;i<end;i++) {
         unsigned char c=(unsigned char)b->data[i];
         if (c=='"' || c=='\\') {out[at++]='\\';out[at++]=(char)c;}
         else if (c>=32 && c<127) out[at++]=(char)c;
         else {
            memcpy(out+at,"\\u00",4); at+=4;
            out[at++]=hex[c>>4];out[at++]=hex[c&15];
         }
      }
      memcpy(out+at,"\"}\n",3);at+=3;
      if (fwrite(out,1,at,stdout)!=at || fflush(stdout)!=0) {
         /* The host stopped reading FD1; don't continue consuming audio. */
         exit(1);
      }
   }
clear:
   b->used=0;b->overflow=false;
}
static void decode_bytes(linebuf_t *b,const unsigned char *data,size_t n) {
   for (size_t i=0;i<n;i++) {
      unsigned char c=data[i];
      if (c=='\n') decoded(b);
      else if (!b->overflow) {
         if (b->used<MAX_LINE) b->data[b->used++]=(char)c;
         else {b->used=0;b->overflow=true;}
      }
   }
}
static bool nonblocking(int fd) {
   int flags=fcntl(fd,F_GETFL,0);
   return flags>=0 && fcntl(fd,F_SETFL,flags|O_NONBLOCK)>=0;
}
static void close_fd(int *fd) {
   if (*fd>=0) {close(*fd);*fd=-1;}
}
static int wait_bounded(pid_t pid) {
   int status=0;
   for (unsigned i=0;i<300;i++) {
      pid_t got=waitpid(pid,&status,WNOHANG);
      if (got==pid) return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
      if (got<0 && errno!=EINTR) return 1;
      struct timespec delay={.tv_sec=0,.tv_nsec=10000000};
      nanosleep(&delay,NULL);
   }
   kill(pid,SIGTERM);
   for (unsigned i=0;i<100;i++) {
      pid_t got=waitpid(pid,&status,WNOHANG);
      if (got==pid) return 1;
      struct timespec delay={.tv_sec=0,.tv_nsec=10000000};
      nanosleep(&delay,NULL);
   }
   kill(pid,SIGKILL);while(waitpid(pid,&status,0)<0 && errno==EINTR){}
   return 1;
}
int main(int argc,char **argv) {
   if (argc!=2 || strcmp(argv[1],"48000")) {
      fprintf(stderr,"usage: rrmodem-acars 48000 (native RX only)\n");
      return 2;
   }
   int input[2]={-1,-1},output[2]={-1,-1};
   if (pipe(input)<0 || pipe(output)<0) {
      perror("acars: pipe");close_fd(&input[0]);close_fd(&input[1]);
      close_fd(&output[0]);close_fd(&output[1]);return 1;
   }
   posix_spawn_file_actions_t actions;
   if (posix_spawn_file_actions_init(&actions)) return 1;
   posix_spawn_file_actions_adddup2(&actions,input[0],STDIN_FILENO);
   posix_spawn_file_actions_adddup2(&actions,output[1],STDOUT_FILENO);
   posix_spawn_file_actions_addopen(&actions,STDERR_FILENO,"/dev/null",O_WRONLY,0);
   posix_spawn_file_actions_addclose(&actions,input[1]);
   posix_spawn_file_actions_addclose(&actions,output[0]);
   if (input[0]!=STDIN_FILENO) posix_spawn_file_actions_addclose(&actions,input[0]);
   if (output[1]!=STDOUT_FILENO) posix_spawn_file_actions_addclose(&actions,output[1]);
   char *const args[]={"acarsdec","-e","-m","4","--sndfile",
                        "file=/dev/stdin,subtype=0x02","--output","oneline:file",NULL};
   pid_t pid=0;
   int err=posix_spawnp(&pid,"acarsdec",&actions,NULL,args,environ);
   posix_spawn_file_actions_destroy(&actions);
   close_fd(&input[0]);close_fd(&output[1]);
   if (err) {
      fprintf(stderr,"rrmodem-acars: acarsdec unavailable: %s\n",strerror(err));
      close_fd(&input[1]);close_fd(&output[0]);return 1;
   }
   signal(SIGPIPE,SIG_IGN);
   if (!nonblocking(4) || !nonblocking(input[1]) || !nonblocking(output[0])) {
      close_fd(&input[1]);close_fd(&output[0]);
      kill(pid,SIGTERM);(void)wait_bounded(pid);return 1;
   }
   unsigned char pcm[PCM_CHUNK],received[4096];
   size_t pcm_len=0,pcm_pos=0;
   bool eof=false,done=false;
   linebuf_t lines={0};
   while (!done) {
      if (eof && pcm_pos==pcm_len) close_fd(&input[1]);
      struct pollfd pfd[3];nfds_t count=0;
      const unsigned in_index=(unsigned)count;
      if (!eof && pcm_pos==pcm_len) pfd[count++]=(struct pollfd){.fd=4,.events=POLLIN};
      const unsigned writer_index=(unsigned)count;
      if (input[1]>=0 && pcm_pos<pcm_len)
         pfd[count++]=(struct pollfd){.fd=input[1],.events=POLLOUT};
      const unsigned out_index=(unsigned)count;
      if (output[0]>=0) pfd[count++]=(struct pollfd){.fd=output[0],.events=POLLIN};
      if (!count) break;
      int rc=poll(pfd,count,1000);
      if (rc<0) {if(errno==EINTR)continue;break;}
      if (!rc) continue;
      if (out_index<count && pfd[out_index].fd==output[0] &&
          (pfd[out_index].revents&(POLLIN|POLLHUP|POLLERR))) {
         ssize_t n=read(output[0],received,sizeof(received));
         if (n>0) decode_bytes(&lines,received,(size_t)n);
         else if (n==0 || (errno!=EINTR && errno!=EAGAIN)) {
            if (lines.used && !lines.overflow) decoded(&lines);
            close_fd(&output[0]);done=true;
         }
      }
      if (writer_index<count && input[1]>=0 &&
          pfd[writer_index].fd==input[1] &&
          (pfd[writer_index].revents&(POLLOUT|POLLERR|POLLHUP))) {
         ssize_t n=write(input[1],pcm+pcm_pos,pcm_len-pcm_pos);
         if (n>0) {
            pcm_pos+=(size_t)n;
            if(pcm_pos==pcm_len)pcm_pos=pcm_len=0;
         } else if (n<0 && errno!=EAGAIN && errno!=EINTR) {
            close_fd(&input[1]);done=true;
         }
      }
      if (in_index<count && !eof && pcm_pos==pcm_len && pfd[in_index].fd==4 &&
          (pfd[in_index].revents&(POLLIN|POLLHUP|POLLERR))) {
         ssize_t n=read(4,pcm,sizeof(pcm));
         if (n>0){pcm_len=(size_t)n;pcm_pos=0;}
         else if (n==0)eof=true;
         else if(errno!=EINTR && errno!=EAGAIN)eof=true;
      }
   }
   close_fd(&input[1]);close_fd(&output[0]);
   return wait_bounded(pid);
}
