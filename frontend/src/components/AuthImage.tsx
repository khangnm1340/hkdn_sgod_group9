import { useEffect, useState } from 'react'
import { fetchImageUrl } from '../api/client'

/**
 * <img> for a protected image: the file is fetched with the Bearer token and
 * shown from an object URL (released on unmount). While loading, a dark tile
 * with the file name is shown, like the Figma placeholders.
 */
export default function AuthImage({ imageId, alt, className = '' }: { imageId: string; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const ctrl = new AbortController()
    let made: string | null = null
    setUrl(null)
    setFailed(false)
    fetchImageUrl(imageId, ctrl.signal)
      .then((u) => {
        if (ctrl.signal.aborted) return URL.revokeObjectURL(u)
        made = u
        setUrl(u)
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setFailed(true)
      })
    return () => {
      ctrl.abort()
      if (made) URL.revokeObjectURL(made)
    }
  }, [imageId])

  if (url) return <img src={url} alt={alt} className={className} />
  return (
    <div className={`${className} thumb-ph`} role="img" aria-label={alt}>
      {failed ? 'Không tải được ảnh' : alt}
    </div>
  )
}
