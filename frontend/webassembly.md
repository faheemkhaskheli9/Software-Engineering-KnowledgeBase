---
title: WebAssembly (Wasm) and WASI
category: frontend
tags: [webassembly, wasm, wasi, component-model, sandbox, browser-performance, plugins, edge]
use_cases:
  - "run an existing C++ or Rust library in the browser instead of rewriting it in JavaScript"
  - "decide whether moving a slow JavaScript function to WebAssembly will really help"
  - "let customers upload plug-ins that run inside our server without trusting them"
  - "ship one small sandboxed binary to edge locations and servers with different CPUs"
  - "understand what WASI and the component model add on top of plain Wasm"
status: draft
last_verified: 2026-12-25
sources:
  - https://webassembly.org/news/2025-09-17-wasm-3.0/
  - https://bytecodealliance.org/articles/WASI-0.3
  - https://wasi.dev/releases/wasi-p3
  - https://wasi.dev/roadmap
---

# WebAssembly (Wasm) and WASI

## Summary
WebAssembly is a compact bytecode for a sandboxed stack machine. Languages such as C, C++ and Rust compile to it, and browsers and stand-alone runtimes turn it into machine code. It gives predictable near-native computation and strong isolation, but a module can do nothing by itself: every file, socket or DOM call must be handed to it by the host. Use it to reuse native code in the browser, to run heavy numeric work, and to host untrusted plug-ins. It is not a general replacement for JavaScript or for containers.

## Key concepts
- **Module and instance:** a module is compiled code (`.wasm`); an instance is that module plus its own memory, tables and globals.
- **Linear memory:** one resizable byte array per instance. Guest pointers are offsets into it, so a guest bug cannot reach host memory. It can still corrupt the guest's own data.
- **Imports and exports:** the only doors in and out. A module with no imports can only compute.
- **Validation:** type and control-flow checks happen before execution, which is what makes fast compilation safe.
- **Core types are numbers:** strings and records must be copied into linear memory and passed as an offset and length. Binding generators hide this step, but the copy still costs time.
- **Wasm 3.0 (September 2025):** the current core standard, with garbage-collected objects, 64-bit memory, multiple memories, exception handling, tail calls and typed references. Built-in garbage collection lets managed languages ship without their own collector.
- **WASI:** standard system interfaces (files, clocks, sockets, HTTP) for Wasm outside the browser. It is capability-based: a program gets handles to particular directories, not the whole file system.
- **Component model:** describes interfaces with rich types (in WIT files), so components written in different languages can call each other.
- **WASI 0.3 (June 2026):** adds native async with stream and future types. A 1.0 release was still ahead on the roadmap when this was checked.

## When to use / scenarios
- **Porting mature native code:** codecs, image and audio processing, CAD kernels, simulation, SQLite in a tab.
- **Compute-heavy browser work** with few boundary crossings: hand over a large buffer, get a large buffer back. Run it in a worker so the page stays responsive.
- **Plug-in systems:** customers' code in a proxy, database or SaaS product, with limits on memory and execution steps.
- **Short edge functions:** modules are small and CPU-independent, and instances can start faster than containers.
- **When NOT to use it:** DOM-heavy interfaces (each update crosses the boundary), small functions the JavaScript engine already optimises, or slow pages whose real problem is the network or bundle size ([[web-performance]]).
- **Also not yet** as a drop-in host for ordinary server programs that need every OS feature. Check that your language's toolchain and libraries support the WASI version you target.

## How it works / example
```
C++/Rust/Go/... --compile--> module.wasm --validate--> engine --> machine code
                                                         ^
   host (browser, server runtime) supplies imports ------+
   guest linear memory: [ stack | static data | heap ........ ]
                               host copies input here, reads the result here
```

A module is small enough to assemble by hand. This builds a valid binary that exports `add(i32, i32) -> i32` and shows the section layout that engines validate:

```python
def leb(n):                                   # unsigned LEB128 integer
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)

def vec(items):
    return leb(len(items)) + b"".join(items)

def section(id_, body):
    return bytes([id_]) + leb(len(body)) + body

I32 = b"\x7f"
functype = b"\x60" + vec([I32, I32]) + vec([I32])
body = vec([]) + b"\x20\x00" + b"\x20\x01" + b"\x6a" + b"\x0b"   # get 0, get 1, add, end
module = (b"\0asm" + (1).to_bytes(4, "little")
          + section(1, vec([functype]))                          # types
          + section(3, vec([leb(0)]))                            # function 0 has type 0
          + section(7, vec([leb(3) + b"add" + b"\x00" + leb(0)]))  # exports
          + section(10, vec([leb(len(body)) + body])))           # code

def sections(data):
    assert data[:4] == b"\0asm"
    pos, found = 8, []
    while pos < len(data):
        sid, pos, size, shift = data[pos], pos + 1, 0, 0
        while True:
            byte, pos = data[pos], pos + 1
            size |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                break
        found.append(sid)
        pos += size
    return found

print(len(module), "bytes:", module.hex())
assert sections(module) == [1, 3, 7, 10]      # note: no import section, so no powers
```

Loading a module in a browser worker, with streaming compilation and an explicit buffer copy:

```js
const { instance } = await WebAssembly.instantiateStreaming(
  fetch("/filter.wasm"), { env: {} });              // nothing granted
const { memory, alloc, blur, dealloc } = instance.exports;   // exported by our own code
const ptr = alloc(pixels.length);
new Uint8Array(memory.buffer, ptr, pixels.length).set(pixels);
blur(ptr, width, height);                            // one call for the whole image
const out = new Uint8Array(memory.buffer, ptr, pixels.length).slice();
dealloc(ptr, pixels.length);
```

For untrusted server-side modules, set four limits: maximum memory, an execution budget (fuel or a deadline), the exact list of imports, and the size of output the host will accept.

## Trade-offs
- **Wasm or JavaScript:** Wasm offers steadier speed and code reuse; JavaScript has direct DOM access, easier debugging and no build step for a second language.
- **Wasm or containers for plug-ins:** Wasm isolates per instance with little overhead and no ambient access; containers run any Linux program unmodified but share the kernel ([[containers-and-docker]]).
- **Boundary cost:** coarse calls over big buffers win; many small calls with strings can be slower than staying in JavaScript.
- **Binary size:** languages that bring a runtime ship more bytes, which can cancel the speed gain on a slow connection.

## Gotchas
- `memory.buffer` is detached when guest memory grows, so typed arrays made before the growth stop working. Create views again after any call that may allocate.
- The server must send `Content-Type: application/wasm`, or streaming compilation is rejected.
- Threads need shared memory, and browsers allow that only on cross-origin isolated pages ([[browser-security-cors-csp-headers]]).
- A strict Content Security Policy blocks compilation until `'wasm-unsafe-eval'` is allowed.
- The sandbox protects the host, not the guest: a buffer overflow in old C code still corrupts that instance's data, and the host must check whatever comes back.
- An infinite loop is valid Wasm. Without a budget it holds the thread for good.
- "WASI support" without a version number says little. Preview 1 modules and 0.2 or 0.3 components are different formats.

## Related
- [[web-performance]] - check that computation is really the problem
- [[compilers-and-interpreters]] - bytecode, JIT and AOT background
- [[browser-security-cors-csp-headers]] - headers that threads and compilation depend on
- [[cdn-and-edge]] - where small sandboxed functions run
- [[containers-and-docker]] - the heavier isolation alternative

## References
- Wasm 3.0 announcement: https://webassembly.org/news/2025-09-17-wasm-3.0/
- Bytecode Alliance, WASI 0.3: https://bytecodealliance.org/articles/WASI-0.3
- WASI 0.3 release page: https://wasi.dev/releases/wasi-p3
- WASI roadmap: https://wasi.dev/roadmap
