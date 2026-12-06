#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../firmware/common/hmac_sha256.h"
static int h2b(const char *h, uint8_t *o, size_t max){ size_t n=strlen(h)/2; if(n>max) return -1;
    for(size_t i=0;i<n;i++){unsigned v; sscanf(h+2*i,"%2x",&v); o[i]=(uint8_t)v;} return (int)n; }
int main(int argc, char **argv){
    static uint8_t key[512], data[70000], out[32];
    if(argc!=3) return 1;
    int kn=h2b(argv[1],key,sizeof key), dn=h2b(argv[2],data,sizeof data);
    if(kn<0||dn<0) return 2;
    convoy_hmac_sha256(key,(size_t)kn,data,(size_t)dn,out);
    for(int i=0;i<32;i++){ printf("%02x",out[i]); }
    printf("\n");
    return 0;
}
