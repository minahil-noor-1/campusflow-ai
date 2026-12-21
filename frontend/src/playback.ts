import { useCallback, useEffect, useRef, useState } from 'react'

const MINUTES_PER_SECOND = 3

export function usePlayback(duration: number) {
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const timeRef = useRef(0)

  function seek(value: number, limit = duration) {
    timeRef.current = Math.max(0, Math.min(limit, value))
    setTime(timeRef.current)
    setPlaying(false)
  }

  function toggle() {
    if (duration <= 0) return
    if (playing) {
      setPlaying(false)
      return
    }
    if (timeRef.current >= duration) {
      timeRef.current = 0
      setTime(0)
    }
    setPlaying(true)
  }

  useEffect(() => {
    if (!playing) return
    let request = 0
    let previous: number | undefined
    function update(now: number) {
      if (previous !== undefined) {
        const elapsed = Math.min(now - previous, 80)
        timeRef.current = Math.min(duration, timeRef.current + elapsed * MINUTES_PER_SECOND * speed / 1000)
        setTime(timeRef.current)
      }
      previous = now
      if (timeRef.current >= duration) {
        setPlaying(false)
      } else {
        request = requestAnimationFrame(update)
      }
    }
    request = requestAnimationFrame(update)
    return () => cancelAnimationFrame(request)
  }, [duration, playing, speed])

  const pause = useCallback(() => setPlaying(false), [])

  return { time, seek, playing, toggle, speed, setSpeed, pause }
}
