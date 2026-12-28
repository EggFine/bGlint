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
            fd_prestat_get: () => 8,
            fd_prestat_dir_name: () => 8,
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
        const readString = (p) => {
            const bytes = new Uint8Array(api.memory.buffer, p);
            return new TextDecoder().decode(bytes.subarray(0, bytes.indexOf(0)));
        };
        const fail = () => {
            throw new Error(readString(api.message()));
        };
        for (const [slot, bytes] of data.files.entries()) {
            const address = api.input(slot, bytes.length);
            if (!address) throw new Error("每张 PNG 文件须在 1 字节至 32 MiB 之间。");
            new Uint8Array(api.memory.buffer, address, bytes.length).set(bytes);
        }
        if (!api.decode(data.channel, data.flip)) fail();
        self.postMessage({ stage: "fit" });
        if (data.layout) {
            const pair = data.layout === "bc5-bc7";
            const info = api.compress(Number(pair), Number(data.feedback), data.method === "radial" ? 1 : data.method === "directional" ? 2 : 0);
            if (!info) fail();
            const audit = JSON.parse(readString(info));
            const planes = [];
            for (let i = 0; i < (pair ? 2 : 1); ++i) {
                const address = api.blockPlane(i);
                if (!address) fail();
                planes.push(api.memory.buffer.slice(address, address + api.size()));
            }
            self.postMessage({ planes, audit }, planes);
            return;
        }
        const report = api.compare(data.threshold, data.drop);
        if (!report) fail();
        const assessment = JSON.parse(readString(report));
        self.postMessage({ stage: "encode" });
        const results = [];
        for (let method = 0; method < 8; method++) {
            const p = api.encode(method);
            if (!p) fail();
            results.push(api.memory.buffer.slice(p, p + api.size()));
        }
        self.postMessage({ results, assessment }, results);
    } catch (e) {
        const error =
            e.name === "CompileError" || e.name === "LinkError"
                ? "当前浏览器无法加载 WebAssembly 烘焙器，请用近期桌面版 Chrome 或 Edge 打开。"
                : String(e.message || e);
        self.postMessage({ error });
    }
};
