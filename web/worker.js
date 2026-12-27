// No filesystem, clock or network services. A fresh worker owns each bake.
self.onmessage = async ({ data }) => {
    try {
        let api;
        const wasi = {
            environ_sizes_get(count, size) {
                const view = new DataView(api.memory.buffer);
                view.setUint32(count, 0, true);
                view.setUint32(size, 0, true);
                return 0;
            },
            environ_get: () => 0,
            fd_close: () => 8,
            fd_seek: () => 8,
            fd_write: () => 8,
            poll_oneoff: () => 52,
            proc_exit(code) {
                throw new Error("WASI exit " + code);
            },
        };
        const { instance } = await WebAssembly.instantiate(data.wasm, { wasi_snapshot_preview1: wasi });
        api = instance.exports;
        api._initialize();
        const fail = () => {
            const message = new Uint8Array(api.memory.buffer, api.message());
            throw new Error(new TextDecoder().decode(message.subarray(0, message.indexOf(0))));
        };
        for (const [slot, bytes] of data.files.entries()) {
            const address = api.input(slot, bytes.length);
            if (!address) throw new Error("每张 PNG 文件须在 1 字节至 32 MiB 之间。");
            new Uint8Array(api.memory.buffer, address, bytes.length).set(bytes);
        }
        if (!api.decode(data.channel, data.flip)) fail();
        const results = [];
        for (const method of [2, 3]) {
            self.postMessage({ stage: method });
            const p = api.bake(method, data.threshold, data.drop);
            if (!p) fail();
            results.push(api.memory.buffer.slice(p, p + api.size()));
        }
        self.postMessage({ results }, results);
    } catch (e) {
        const error =
            e.name === "CompileError" || e.name === "LinkError"
                ? "当前浏览器无法加载 WebAssembly 烘焙器，请用近期桌面版 Chrome 或 Edge 打开。"
                : String(e.message || e);
        self.postMessage({ error });
    }
};
