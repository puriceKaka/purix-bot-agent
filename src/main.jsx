import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './styles.css';
import './menu-overrides.css';
import './baseline.css';

createRoot(document.getElementById('root')).render(<App />);
