import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

// Browser features that jsdom does not have.
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.scrollIntoView = () => {}
Element.prototype.hasPointerCapture = () => false
