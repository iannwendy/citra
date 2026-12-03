import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { resolve as resolvePath } from 'node:path';
import { fileURLToPath, URL } from 'node:url';

const defaultApiTarget = existsSync('/.dockerenv')
  ? 'http://api:8000'
  : 'http://127.0.0.1:8000';

/**
 * Conflict Resolution #4 ([THEME-03] + [PERF-04] + CSP):
 * Keeps `/theme-init.js` as a strict CSP-safe external script (zero brittle
 * inline SHA-256 hashes) while emitting a content-hashed `/assets/theme-init.<hash>.js`
 * copy in production builds so Nginx serves it with `Cache-Control: immutable`.
 */
function hashedThemeInitPlugin(): Plugin {
  let hashedPath: string | null = null;
  const publicScriptPath = resolvePath(
    fileURLToPath(new URL('.', import.meta.url)),
    'public/theme-init.js',
  );

  return {
    name: 'citra-hashed-theme-init',
    apply: 'build',
    buildStart() {
      if (!existsSync(publicScriptPath)) return;
      const source = readFileSync(publicScriptPath, 'utf-8');
      const hash = createHash('sha256').update(source).digest('hex').slice(0, 8);
      const fileName = `assets/theme-init.${hash}.js`;
      hashedPath = `/${fileName}`;
      this.emitFile({
        type: 'asset',
        fileName,
        source,
      });
    },
    transformIndexHtml(html) {
      if (!hashedPath) return html;
      return html.replace(
        '<script src="/theme-init.js"></script>',
        `<script src="${hashedPath}"></script>`,
      );
    },
  };
}

export default defineConfig({
  plugins: [react(), hashedThemeInitPlugin()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    // Split large dependency trees into separate chunks so they can be cached
    // independently across deploys. Vendor (React) and UI (Radix + Lucide + shared ui/)
    // rarely change, and experimentalMinChunkSize prevents micro-chunk waterfalls ([PERF-10]).
    rollupOptions: {
      output: {
        experimentalMinChunkSize: 10000,
        manualChunks(id) {
          if (
            id.includes('node_modules/react/') ||
            id.includes('node_modules/react-dom/') ||
            id.includes('node_modules/react-router') ||
            id.includes('node_modules/@remix-run/router') ||
            id.includes('node_modules/scheduler/')
          ) {
            return 'vendor';
          }
          if (id.includes('node_modules/@tanstack/')) {
            return 'query';
          }
          if (id.includes('/src/components/ui/motion-features')) {
            return 'motion-dom-max';
          }
          if (
            id.includes('node_modules/motion') ||
            id.includes('node_modules/framer-motion')
          ) {
            return 'motion';
          }
          if (
            id.includes('node_modules/i18next') ||
            id.includes('node_modules/react-i18next') ||
            id.includes('/src/i18n/')
          ) {
            return 'i18n';
          }
          if (
            id.includes('node_modules/@radix-ui/') ||
            id.includes('node_modules/lucide-react') ||
            id.includes('node_modules/class-variance-authority') ||
            id.includes('node_modules/clsx') ||
            id.includes('node_modules/tailwind-merge') ||
            id.includes('/src/components/ui/')
          ) {
            return 'ui';
          }
          if (id.includes('/src/components/landing/')) {
            return 'landing-widgets';
          }
          if (
            id.includes('/src/pages/LoginPage') ||
            id.includes('/src/pages/RegisterPage') ||
            id.includes('/src/components/AuthSplitShell') ||
            id.includes('/src/components/GoogleAuthButton')
          ) {
            return 'auth';
          }
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || defaultApiTarget,
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4173,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || defaultApiTarget,
        changeOrigin: true,
      },
    },
  },
});
