import { defineConfig } from 'vite'
export default defineConfig({
  server: {proxy: {'/api': 'http://127.0.0.1:3000'}},
  build: {rollupOptions: {output: {manualChunks: {'charts': ['echarts/core', 'echarts/charts', 'echarts/components', 'echarts/renderers']}}}},
})
