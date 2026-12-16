import { describe, expect, it } from 'vitest'

import { sameHostAsApi } from './api'

const API = 'http://127.0.0.1:8000/api/v1'

describe('sameHostAsApi', () => {
  it('moves a localhost page to the API host, keeping port, path and query', () => {
    expect(
      sameHostAsApi('http://localhost:5173/setup?google=denied', API),
    ).toBe('http://127.0.0.1:5173/setup?google=denied')
    expect(
      sameHostAsApi(
        'http://127.0.0.1:5173/ask',
        'http://localhost:8000/api/v1',
      ),
    ).toBe('http://localhost:5173/ask')
  })

  it('leaves a page alone on the API host or off loopback', () => {
    expect(sameHostAsApi('http://127.0.0.1:5173/ask', API)).toBeNull()
    expect(
      sameHostAsApi(
        'https://app.example.com/ask',
        'https://api.example.com/api/v1',
      ),
    ).toBeNull()
    expect(sameHostAsApi('http://192.168.1.5:5173/ask', API)).toBeNull()
  })
})
