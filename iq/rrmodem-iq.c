// SPDX-License-Identifier: GPL-2.0-only
// Headless external IQ demodulation bridge. FD6=CS16 I/Q; FD1=bounded JSON.
// No SDR capture, soundcard, rig/PTT, network socket or transmit privileges.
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
enum { MAX_CHANNELS=16, MAX_TEXT=384, IQ_CHUNK=16384 };
typedef struct {char text[MAX_TEXT+1];size_t used;bool overflow;} lines_t;

static bool parse_hz(const char *s,long long lo,long long hi,long long *n) {
   if (!s || !*s || strlen(s)>10) return false;
   for (const char *p=s;*p;p++) if (*p<'0' || *p>'9')return false;
   errno=0;
   char *end=NULL;
   long long value=strtoll(s,&end,10);
   if (errno || end==s || *end || value<lo || value>hi)return false;
   *n=value;return true;
}
static bool get_args(int argc,char **argv,bool *hfdl,char *rate_text,
                     char *center_text,char *oversample_text,
                     char channels[MAX_CHANNELS][32],unsigned *nchannels) {
   if (argc!=4)return false;
   const char *base=strrchr(argv[0],'/');
   base=base?base+1:argv[0];
   if (!strcmp(base,"rrmodem-hfdl"))*hfdl=true;
   else if (!strcmp(base,"rrmodem-vdl2"))*hfdl=false;
   else return false;
   long long rate,center;
   if (!parse_hz(argv[1],1,4200000,&rate) ||
       !parse_hz(argv[2],*hfdl?2000000:118000000,
                  *hfdl?30000000:138000000,&center))
      return false;
   if (*hfdl) {
      if (rate!=12000 && rate!=48000 && rate!=96000 &&
          rate!=192000 && rate!=250000 && rate!=500000)return false;
   } else if (rate<105000 || rate>4200000 || rate%105000) return false;
   snprintf(rate_text,16,"%lld",rate);
   snprintf(center_text,32,"%lld",center);
   snprintf(oversample_text,16,"%lld",rate/105000);
   const char *cur=argv[3];unsigned count=0;
   while (*cur) {
      if (count==MAX_CHANNELS)return false;
      const char *end=strchr(cur,',');
      size_t len=end?(size_t)(end-cur):strlen(cur);
      if (!len || len>10)return false;
      char word[16];memcpy(word,cur,len);word[len]=0;
      long long channel;
      if (!parse_hz(word,*hfdl?2000000:118000000,
                          *hfdl?30000000:138000000,&channel) ||
          llabs(channel-center)*10LL>rate*4LL)
         return false;
      for (unsigned i=0;i<count;i++) {
         long long prior;
         if (!parse_hz(channels[i],1,138000000,&prior))return false;
         if (prior==channel)return false;
      }
      snprintf(channels[count],32,"%lld",channel);
      count++;
      if (!end)break;
      cur=end+1;
   }
   if (!count)return false;
   *nchannels=count;return true;
}
static void close_fd(int *fd) {if(*fd>=0){close(*fd);*fd=-1;}}
static bool nonblocking(int fd) {
   int flags=fcntl(fd,F_GETFL,0);
   return flags>=0 && fcntl(fd,F_SETFL,flags|O_NONBLOCK)>=0;
}
static int child_wait(pid_t pid) {
   int status=0;
   for (unsigned i=0;i<300;i++) {
      pid_t got=waitpid(pid,&status,WNOHANG);
      if(got==pid)return WIFEXITED(status)?WEXITSTATUS(status):1;
      if(got<0 && errno!=EINTR)return 1;
      struct timespec pause={0,10000000};nanosleep(&pause,NULL);
   }
   kill(pid,SIGTERM);
   for(unsigned i=0;i<100;i++) {
      pid_t got=waitpid(pid,&status,WNOHANG);
      if(got==pid)return 1;
      struct timespec pause={0,10000000};nanosleep(&pause,NULL);
   }
   kill(pid,SIGKILL);while(waitpid(pid,&status,0)<0 && errno==EINTR){}
   return 1;
}
static void emit(lines_t *lines,const char *engine,const char *mode) {
   if (!lines->used || lines->overflow)goto reset;
   size_t begin=0,end=lines->used;
   while(begin<end && (lines->text[begin]==' ' || lines->text[begin]=='\r' || lines->text[begin]=='\t'))begin++;
   while(end>begin && (lines->text[end-1]==' ' || lines->text[end-1]=='\r' || lines->text[end-1]=='\t'))end--;
   if(end>begin) {
      static const char hex[]="0123456789abcdef";
      char out[6*MAX_TEXT+128];
      int n=snprintf(out,sizeof(out),"{\"type\":\"%s.decode\",\"mode\":\"%s\",\"text\":\"",engine,mode);
      if(n<=0 || (size_t)n>=sizeof(out))exit(1);
      size_t used=(size_t)n;
      for(size_t i=begin;i<end;i++) {
         unsigned char c=(unsigned char)lines->text[i];
         if(c=='"' || c=='\\'){out[used++]='\\';out[used++]=(char)c;}
         else if(c>=32 && c<127)out[used++]=(char)c;
         else {
            memcpy(out+used,"\\u00",4);used+=4;
            out[used++]=hex[c>>4];out[used++]=hex[c&15];
         }
      }
      memcpy(out+used,"\"}\n",3);used+=3;
      if(fwrite(out,1,used,stdout)!=used || fflush(stdout))exit(1);
   }
reset:
   lines->used=0;lines->overflow=false;
}
static void feed(lines_t *lines,const unsigned char *p,size_t len,
                 const char *engine,const char *mode) {
   for(size_t i=0;i<len;i++) {
      if(p[i]=='\n')emit(lines,engine,mode);
      else if(!lines->overflow) {
         if(lines->used<MAX_TEXT)lines->text[lines->used++]=(char)p[i];
         else {lines->used=0;lines->overflow=true;}
      }
   }
}
int main(int argc,char **argv) {
   bool hfdl;
   char rate[16],center[32],oversample[16],channels[MAX_CHANNELS][32];
   unsigned nchannels=0;
   if (!get_args(argc,argv,&hfdl,rate,center,oversample,channels,&nchannels)) {
      fprintf(stderr,"usage: rrmodem-hfdl|rrmodem-vdl2 rate_hz center_hz channel_hz[,channel_hz]\n");
      return 2;
   }
   char center_khz[32],channel_khz[MAX_CHANNELS][32];
   long long center_hz=strtoll(center,NULL,10);
   snprintf(center_khz,sizeof(center_khz),"%lld.%03lld",center_hz/1000,center_hz%1000);
   for(unsigned i=0;i<nchannels;i++) {
      long long hz=strtoll(channels[i],NULL,10);
      snprintf(channel_khz[i],sizeof(channel_khz[i]),"%lld.%03lld",hz/1000,hz%1000);
   }
   char *cmd[40]={0};unsigned n=0;
   const char *engine=hfdl?"hfdl":"vdl2";
   const char *exe=hfdl?"dumphfdl":"dumpvdl2";
   cmd[n++]=(char *)exe;cmd[n++]="--iq-file";cmd[n++]="-";
   if(hfdl) {
      cmd[n++]="--sample-rate";cmd[n++]=rate;
      cmd[n++]="--sample-format";cmd[n++]="CS16";
      cmd[n++]="--read-buffer-size";cmd[n++]="16384";
      cmd[n++]="--centerfreq";cmd[n++]=center_khz;
      for(unsigned i=0;i<nchannels;i++)cmd[n++]=channel_khz[i];
   } else {
      cmd[n++]="--sample-format";cmd[n++]="S16_LE";
      cmd[n++]="--oversample";cmd[n++]=oversample;
      cmd[n++]="--centerfreq";cmd[n++]=center;
      for(unsigned i=0;i<nchannels;i++)cmd[n++]=channels[i];
   }
   cmd[n]=NULL;
   int input[2]={-1,-1},output[2]={-1,-1};
   if(pipe(input)<0 || pipe(output)<0){
      perror("IQ adapter pipe");close_fd(&input[0]);close_fd(&input[1]);
      close_fd(&output[0]);close_fd(&output[1]);return 1;
   }
   posix_spawn_file_actions_t actions;
   if(posix_spawn_file_actions_init(&actions))return 1;
   posix_spawn_file_actions_adddup2(&actions,input[0],STDIN_FILENO);
   posix_spawn_file_actions_adddup2(&actions,output[1],STDOUT_FILENO);
   posix_spawn_file_actions_addopen(&actions,STDERR_FILENO,"/dev/null",O_WRONLY,0);
   posix_spawn_file_actions_addclose(&actions,input[1]);
   posix_spawn_file_actions_addclose(&actions,output[0]);
   if(input[0]!=STDIN_FILENO)posix_spawn_file_actions_addclose(&actions,input[0]);
   if(output[1]!=STDOUT_FILENO)posix_spawn_file_actions_addclose(&actions,output[1]);
   pid_t pid;
   int spawn_rc=posix_spawnp(&pid,exe,&actions,NULL,cmd,environ);
   posix_spawn_file_actions_destroy(&actions);
   close_fd(&input[0]);close_fd(&output[1]);
   if(spawn_rc) {
      fprintf(stderr,"rrmodem-%s: %s unavailable: %s\n",engine,exe,strerror(spawn_rc));
      close_fd(&input[1]);close_fd(&output[0]);return 1;
   }
   signal(SIGPIPE,SIG_IGN);
   if(!nonblocking(6) || !nonblocking(input[1]) || !nonblocking(output[0])){
      close_fd(&input[1]);close_fd(&output[0]);
      kill(pid,SIGTERM);(void)child_wait(pid);return 1;
   }
   unsigned char iq[IQ_CHUNK+3],tail[3]={0},rx[4096];
   size_t pending=0,offset=0,carry=0;
   bool eof=false,done=false;
   lines_t lines={0};
   while(!done) {
      if(eof && offset==pending)close_fd(&input[1]);
      struct pollfd pfd[3];nfds_t count=0;
      unsigned reader=(unsigned)count;
      if(!eof && offset==pending)pfd[count++]=(struct pollfd){.fd=6,.events=POLLIN};
      unsigned writer=(unsigned)count;
      if(input[1]>=0 && offset<pending)pfd[count++]=(struct pollfd){.fd=input[1],.events=POLLOUT};
      unsigned output_index=(unsigned)count;
      if(output[0]>=0)pfd[count++]=(struct pollfd){.fd=output[0],.events=POLLIN};
      if(!count)break;
      int ready=poll(pfd,count,1000);
      if(ready<0){if(errno==EINTR)continue;break;}
      if(!ready)continue;
      if(output_index<count && pfd[output_index].fd==output[0] &&
         (pfd[output_index].revents&(POLLIN|POLLHUP|POLLERR))) {
         ssize_t got=read(output[0],rx,sizeof(rx));
         if(got>0)feed(&lines,rx,(size_t)got,engine,hfdl?"HFDL":"VDL2");
         else if(got==0 || (errno!=EINTR && errno!=EAGAIN)) {
            if(lines.used && !lines.overflow)emit(&lines,engine,hfdl?"HFDL":"VDL2");
            close_fd(&output[0]);done=true;
         }
      }
      if(writer<count && input[1]>=0 && pfd[writer].fd==input[1] &&
         (pfd[writer].revents&(POLLOUT|POLLERR|POLLHUP))) {
         ssize_t got=write(input[1],iq+offset,pending-offset);
         if(got>0){offset+=(size_t)got;if(offset==pending)offset=pending=0;}
         else if(got<0 && errno!=EINTR && errno!=EAGAIN)
            close_fd(&input[1]);
      }
      if(reader<count && !eof && offset==pending && pfd[reader].fd==6 &&
         (pfd[reader].revents&(POLLIN|POLLHUP|POLLERR))) {
         memcpy(iq,tail,carry);
         ssize_t got=read(6,iq+carry,IQ_CHUNK);
         if(got>0){
            size_t all=carry+(size_t)got;
            pending=all&~(size_t)3;offset=0;
            carry=all-pending;
            memcpy(tail,iq+pending,carry);
         } else if(got==0)eof=true;
         else if(errno!=EINTR && errno!=EAGAIN)eof=true;
      }
   }
   close_fd(&input[1]);close_fd(&output[0]);
   return child_wait(pid);
}
