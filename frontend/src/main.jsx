import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'

function App() {
  const [database, setDatabase] = useState('checking')

  useEffect(() => {
    fetch('/ready')
      .then((res) => res.json())
      .then((body) => setDatabase(body.database))
      .catch(() => setDatabase('unreachable'))
  }, [])

  return (
    <main style={{ fontFamily: 'system-ui', margin: '3rem auto', maxWidth: '32rem' }}>
      <h1>Dellivery NDR agent</h1>
      <p>Skeleton is running. Database: {database}</p>
    </main>
  )
}

createRoot(document.getElementById('root')).render(<StrictMode><App /></StrictMode>)
