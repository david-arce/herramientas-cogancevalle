import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App.jsx';
import { SesionProvider } from './sesion.jsx';
import './estilos/navbar.css';

createRoot(document.getElementById('root')).render(
    <StrictMode>
        <SesionProvider>
            <BrowserRouter>
                <App />
            </BrowserRouter>
        </SesionProvider>
    </StrictMode>,
);
