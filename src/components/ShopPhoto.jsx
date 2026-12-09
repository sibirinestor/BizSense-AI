/* Photo locale de boutique ou de marché, avec déclinaison WebP quand elle existe. */
export default function ShopPhoto({ src, alt, width = 1200, height = 1800, className = '', eager = false }) {
  const webp = /\.(jpe?g|png)$/i.test(src) ? src.replace(/\.(jpe?g|png)$/i, '.webp') : null

  return (
    <picture>
      {webp ? <source type="image/webp" srcSet={webp} /> : null}
      <img
        src={src}
        alt={alt}
        width={width}
        height={height}
        loading={eager ? 'eager' : 'lazy'}
        decoding="async"
        className={className}
      />
    </picture>
  )
}
