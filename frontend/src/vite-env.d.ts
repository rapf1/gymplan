/// <reference types="vite/client" />

// Optional frontend env vars. Never put secrets here: VITE_* ships to the browser.
interface ImportMetaEnv {
  readonly VITE_API_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
