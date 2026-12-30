import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { Providers } from '@/app/providers/providers'
import { createRouter } from '@/app/router/router'
import './index.css'

const root = document.getElementById('root')
if (!root) throw new Error('The page has no root element.')
createRoot(root).render(<StrictMode><Providers><RouterProvider router={createRouter()} /></Providers></StrictMode>)
