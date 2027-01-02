import fs from 'node:fs'
import path from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

function serveOnnxModelsPlugin(): Plugin {
  const modelsDir = path.resolve(__dirname, '../ai/onnx/models')
  return {
    name: 'serve-onnx-models',
    configureServer(server) {
      server.middlewares.use('/onnx-models', (req, res, next) => {
        const rel = (req.url || '/').split('?')[0].replace(/^\/+/, '')
        const filePath = path.join(modelsDir, rel)
        if (fs.existsSync(filePath) && fs.statSync(filePath).isFile()) {
          res.setHeader('Content-Type', 'application/octet-stream')
          fs.createReadStream(filePath).pipe(res)
          return
        }
        next()
      })
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), serveOnnxModelsPlugin()],
  resolve: {
    alias: {
      '@onnx': path.resolve(__dirname, '../ai/onnx'),
      'onnxruntime-web': path.resolve(__dirname, 'node_modules/onnxruntime-web'),
      'tesseract.js': path.resolve(__dirname, 'node_modules/tesseract.js'),
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
