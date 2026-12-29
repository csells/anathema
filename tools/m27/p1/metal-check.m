// Run in a logged-in session. The pixel oracle and the visible result are independent checks.
#import <Cocoa/Cocoa.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#include <unistd.h>
enum { W=512, H=256 };
static void require(BOOL ok, NSString *where, NSError *e) {
    if (!ok) {
        fprintf(stderr, "FAIL %s %s\n", where.UTF8String, e ? e.description.UTF8String : "");
        exit(2);
    }
}
static uint32_t pixel(unsigned x, unsigned y, unsigned frame) {
    // BGRA bytes in a little endian word. Eight black/white ID bars over four color patches.
    const uint32_t colors[] = {0xffff0000, 0xff00ff00, 0xff0000ff, 0xffffffff};
    if (y < 64) return (frame >> (x / 64)) & 1 ? 0xffffffff : 0xff000000;
    return colors[(x/128+frame)%4];
}
static int verify(const uint32_t *data, unsigned f) {
    unsigned wrong=0;
    for (unsigned y=0;y<H;y++) for (unsigned x=0;x<W;x++) {
        uint32_t expected=pixel(x,y,f), got=data[y*W+x];
        if (expected!=got && wrong++==0)
            fprintf(stderr,"frame %u first difference at %u,%u got %08x expected %08x\n",f,x,y,got,expected);
    }
    return wrong;
}
int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc==2 && !strcmp(argv[1],"--self-test")) {
            uint32_t *buf=calloc(W*H,sizeof(*buf));
            if (!buf) return 2;
            for (unsigned f=0;f<256;f++) {
                for (unsigned i=0;i<W*H;i++) buf[i]=pixel(i%W,i/W,f);
                if (verify(buf,f) || buf[64*W+128*((4-f%4)%4)]!=0xffff0000) return 3;
            }
            buf[0]=0xff000000;
            int count=verify(buf,255); free(buf);
            printf("CPU negative control found %d changed pixel(s)\n",count);
            return count!=1;
        }
        if (argc!=1) return 64;
        alarm(40);
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        [NSApp finishLaunching];
        id<MTLDevice> gpu=MTLCreateSystemDefaultDevice();
        require(gpu!=nil,@"default device",nil);
        printf("device=%s registry=%llx\n",gpu.name.UTF8String,(unsigned long long)gpu.registryID);
        fflush(stdout);
        NSError *err=nil;
        NSString *shader=@"#include <metal_stdlib>\nusing namespace metal;\n"
        @"vertex float4 full(uint id [[vertex_id]]) { return float4(id==1 ? 3.0:-1.0,id==2 ? 3.0:-1.0,0.0,1.0); }\n"
        @"fragment float4 color(float4 p [[position]], constant uint& n [[buffer(0)]]) {"
        @"uint x=uint(p.x); if(p.y<64.0) {float v=float((n>>(x/64))&1u); return float4(v,v,v,1);}"
        @"uint i=(x/128+n)%4; return float4(float(i==0||i==3),float(i==1||i==3),float(i>=2),1);}";
        id<MTLLibrary> lib=[gpu newLibraryWithSource:shader options:nil error:&err];
        require(lib!=nil,@"compile shaders",err);
        MTLRenderPipelineDescriptor *desc=[MTLRenderPipelineDescriptor new];
        desc.vertexFunction=[lib newFunctionWithName:@"full"];
        desc.fragmentFunction=[lib newFunctionWithName:@"color"];
        desc.colorAttachments[0].pixelFormat=MTLPixelFormatBGRA8Unorm;
        id<MTLRenderPipelineState> pipeline=[gpu newRenderPipelineStateWithDescriptor:desc error:&err];
        require(pipeline!=nil,@"pipeline",err);
        id<MTLCommandQueue> queue=[gpu newCommandQueue];
        id<MTLBuffer> buf=[gpu newBufferWithLength:W*H*4 options:MTLResourceStorageModeShared];
        require(buf && queue,@"readback and queue",nil);
        NSWindow *win=[[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,W,H)
            styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        CAMetalLayer *layer=[CAMetalLayer layer];
        layer.device=gpu; layer.pixelFormat=MTLPixelFormatBGRA8Unorm;
        layer.framebufferOnly=NO;
        win.contentView.wantsLayer=YES; win.contentView.layer=layer;
        [win center]; [win makeKeyAndOrderFront:nil]; [NSApp activateIgnoringOtherApps:YES];
        layer.drawableSize=CGSizeMake(W,H);
        for (unsigned f=0;f<16;f++) @autoreleasepool {
            win.title=[NSString stringWithFormat:@"Metal draw %02u",f];
            id<CAMetalDrawable> drawable=[layer nextDrawable];
            require(drawable && drawable.texture.width==W && drawable.texture.height==H,@"drawable size",nil);
            MTLRenderPassDescriptor *pass=[MTLRenderPassDescriptor renderPassDescriptor];
            pass.colorAttachments[0].texture=drawable.texture;
            pass.colorAttachments[0].loadAction=MTLLoadActionClear;
            pass.colorAttachments[0].clearColor=MTLClearColorMake(1,0,1,1);
            pass.colorAttachments[0].storeAction=MTLStoreActionStore;
            id<MTLCommandBuffer> cb=[queue commandBuffer];
            id<MTLRenderCommandEncoder> draw=[cb renderCommandEncoderWithDescriptor:pass];
            require(draw!=nil,@"render encoder",nil);
            [draw setRenderPipelineState:pipeline];
            [draw setFragmentBytes:&f length:sizeof(f) atIndex:0];
            [draw drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
            [draw endEncoding];
            id<MTLBlitCommandEncoder> blit=[cb blitCommandEncoder];
            require(blit!=nil,@"blit encoder",nil);
            [blit copyFromTexture:drawable.texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
                sourceSize:MTLSizeMake(W,H,1) toBuffer:buf destinationOffset:0 destinationBytesPerRow:W*4 destinationBytesPerImage:W*H*4];
            [blit endEncoding]; [cb presentDrawable:drawable]; [cb commit]; [cb waitUntilCompleted];
            require(cb.status==MTLCommandBufferStatusCompleted,@"command completion",cb.error);
            int wrong=verify(buf.contents,f);
            printf("frame=%02u mismatches=%d of %d\n",f,wrong,W*H); fflush(stdout);
            if (wrong) return 1;
            NSDate *until=[NSDate dateWithTimeIntervalSinceNow:0.55];
            while (until.timeIntervalSinceNow>0) {
                NSEvent *event=[NSApp nextEventMatchingMask:NSEventMaskAny untilDate:until inMode:NSDefaultRunLoopMode dequeue:YES];
                if (event) [NSApp sendEvent:event];
            }
        }
        [win orderOut:nil];
        puts("PASS readback only. Compare the independently observed display with the IDs.");
    }
    return 0;
}
