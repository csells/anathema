/* AnathemaFBMem: give the boot GPU's framebuffer provider a deviceMemory range covering the
 * loader GOP console framebuffer (stolen low memory 0x80800000, outside every iGPU PCI BAR) so
 * IOBootNDRV::fromRegistryEntry (IONDRVSupport) can map it. Without it fromRegistryEntry returns
 * NULL -> enableController "Not usable" -> IOFramebuffer::open fails -> WindowServer/CoreDisplay
 * CGXMappedDisplayStart asserts (FB 0 of N opened).
 *
 * fromRegistryEntry calls getDeviceMemoryWithIndex on IONDRVFramebuffer's provider (fNub). On
 * Lynx the chain is IOPCIDevice(0:2:0) -> "display" nub -> IONDRVFramebuffer, so fNub is the
 * "display" nub, not the IOPCIDevice. We therefore attach to BOTH (IOPCIClassMatch on the GPU
 * IOPCIDevice, and IONameMatch=display on the nub) under our own IOMatchCategory, and add the
 * range to whichever provider we matched. The base and length are Lynx's own (a ThinkPad P1 Gen 7).
 *
 * The vendor gate also lets the NVIDIA dGPU (0x10de) through. That is left over from an experiment
 * and is not needed once step 70's M27_NODGPUFB=1 keeps a framebuffer off that GPU, but it is what the
 * build that reached the desktop contained. Plan 0001 has narrowing it to 0x8086 as open work. */
#include <IOKit/IOService.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOLib.h>
#include <libkern/c++/OSArray.h>
#include <libkern/c++/OSData.h>

#define ANFBMEM_BASE 0x80800000ULL
#define ANFBMEM_LEN  0x04000000ULL

class AnathemaFBMem : public IOService {
    OSDeclareDefaultStructors(AnathemaFBMem)
public:
    virtual bool start(IOService *provider) APPLE_KEXT_OVERRIDE;
};

OSDefineMetaClassAndStructors(AnathemaFBMem, IOService)

static uint32_t anfbmem_vendor(IORegistryEntry *e) {
    for (int i = 0; e && i < 5; i++) {
        OSData *d = OSDynamicCast(OSData, e->getProperty("vendor-id"));
        if (d && d->getLength() >= 2) {
            const uint8_t *b = (const uint8_t *)d->getBytesNoCopy();
            return (uint32_t)b[0] | ((uint32_t)b[1] << 8);
        }
        e = e->getParentEntry(gIOServicePlane);
    }
    return 0;
}

bool AnathemaFBMem::start(IOService *provider) {
    if (!IOService::start(provider)) return false;

    const char *pcls = provider->getMetaClass()->getClassName();
    const char *pname = provider->getName();
    uint32_t vendor = anfbmem_vendor(provider);
    OSArray *cur = provider->getDeviceMemory();
    unsigned precount = cur ? cur->getCount() : 0;
    IOLog("AnathemaFBMem: match provider %s '%s' vendor 0x%04x preDevMem %u\n",
          pcls, pname ? pname : "?", vendor, precount);

    if (vendor != 0x8086 && vendor != 0x10de) {
        IOLog("AnathemaFBMem: provider not a known GPU; no-op\n");
        return true;
    }

    OSArray *arr = cur ? OSArray::withArray(cur) : OSArray::withCapacity(1);
    if (!arr) return true;
    IODeviceMemory *md = IODeviceMemory::withRange((IOPhysicalAddress)ANFBMEM_BASE,
                                                   (IOPhysicalLength)ANFBMEM_LEN);
    if (!md) { arr->release(); return true; }
    arr->setObject(md);
    md->release();
    provider->setDeviceMemory(arr);
    arr->release();

    IOLog("AnathemaFBMem: ADDED FB deviceMemory 0x%llx len 0x%llx to %s '%s' (now %u ranges)\n",
          (unsigned long long)ANFBMEM_BASE, (unsigned long long)ANFBMEM_LEN,
          pcls, pname ? pname : "?", provider->getDeviceMemoryCount());
    return true;
}
