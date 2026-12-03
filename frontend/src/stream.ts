export async function* readEvents(response: Response) {
  if (!response.body) throw new Error('浏览器没有收到数据流')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += value
      let boundary
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index)
        buffer = buffer.slice(boundary.index + boundary[0].length)
        const lines = frame.split(/\r?\n/)
        const name = lines.find(line => line.startsWith('event:'))?.slice(6).trim()
        const data = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart())
        if (name && data.length) yield { name, data: JSON.parse(data.join('\n')) }
      }
    }
  } finally {
    await reader.cancel()
    reader.releaseLock()
  }
}
