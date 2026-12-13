import React from 'react';
import ReactDOM from 'react-dom/client';
import { PrivateGate } from './PrivateGate';
import './index.css';

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <PrivateGate />
  </React.StrictMode>
);
