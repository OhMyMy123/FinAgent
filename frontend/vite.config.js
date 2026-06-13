const react = require("@vitejs/plugin-react");

/** @type {import('vite').UserConfig} */
module.exports = {
  plugins: [react()],
  server: {
    port: 8888,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on("proxyRes", (proxyRes, req) => {
            if (req.url?.includes("/stream")) {
              delete proxyRes.headers["content-length"];
              proxyRes.headers["cache-control"] = "no-cache, no-transform";
              proxyRes.headers["x-accel-buffering"] = "no";
            }
          });
        },
      },
    },
  },
};
