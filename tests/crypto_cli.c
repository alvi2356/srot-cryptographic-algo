#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../firmware/common/srot.h"
#include "../firmware/common/aes128.h"
static int h2b(const char *h, uint8_t *o, size_t max){ size_t n=strlen(h)/2; if(n>max) return -1;
    for(size_t i=0;i<n;i++){unsigned v; sscanf(h+2*i,"%2x",&v); o[i]=(uint8_t)v;} return (int)n; }
int main(int argc, char **argv){
    if(argc!=5){fprintf(stderr,"usage: %s srot|aes key_hex iv_or_nonce_hex data_hex\n",argv[0]);return 1;}
    static uint8_t key[16], iv[16], in[70000], out[70000];
    if(h2b(argv[2],key,16)!=16) return 2;
    int ivn=h2b(argv[3],iv,16); int n=h2b(argv[4],in,sizeof in); if(n<0||ivn!=8) return 3;
    if(!strcmp(argv[1],"srot")){ srot_ctx c; srot_init(&c,key,iv); srot_crypt(&c,in,out,(size_t)n); }
    else { aes128_ctx a; uint8_t ctr[16]={0}; memcpy(ctr,iv,8); convoy_aes128_init(&a,key); convoy_aes128_ctr_crypt(&a,ctr,in,out,(size_t)n); }
    for(int i=0;i<n;i++){ printf("%02x",out[i]); }
    printf("\n");
    return 0;
}
