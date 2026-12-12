NETCAP_VERSION = "0.1.0"
FORMAT_VERSION = 1
MAX_SCROLLS = 30
BODY_TYPES = {"document", "xhr", "fetch", "script"}
STORAGE_JS = """() => {
    const dump = (store) => {
        const out = {};
        for (let i = 0; i < store.length; i++) {
            const key = store.key(i);
            out[key] = store.getItem(key);
        }
        return out;
    };
    return {
        origin: location.origin,
        local: dump(localStorage),
        session: dump(sessionStorage),
    };
}"""