// Pure helpers for deid-guard's hooks: reading and rewriting message content,
// and recognising the paths the plugin guards.

export type Block = { type: string; [key: string]: unknown }
export type Content = string | readonly Block[]

const DATA_EXT = /\.(csv|tsv|xlsx|jsonl?)$/i
const DOCUMENT_EXT = /\.(txt|md|markdown|docx)$/i
const MEDIA_EXT = /\.(png|jpe?g|gif|webp|bmp|tiff?|heic|pdf)$/i
const GENERATED = /(^|\/)\.deid\/(out|cards)\//i
const STATE = /\.deid(?![\\/]+(out|cards)\b)|map\.sqlite/i
const TOKEN = /\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*_\d{6}\b/
const DATA_IN_COMMAND = 'csv|tsv|xlsx|jsonl?|txt|md|markdown|docx'
const PATH_IN_COMMAND =
  /(['"])([^'"\n]*?\.(?:csv|tsv|xlsx|jsonl?|txt|md|markdown|docx))\1|([^\s'"()=;&|<>,]+\.(?:csv|tsv|xlsx|jsonl?|txt|md|markdown|docx))(?![\w.])/gi

export const isDataFile = (path: string): boolean => DATA_EXT.test(path)
export const isDocument = (path: string): boolean => DOCUMENT_EXT.test(path)
export const isMedia = (path: string): boolean => MEDIA_EXT.test(path)
/** Files whose content the engine reads before the model does. */
export const isGuarded = (path: string): boolean => isDataFile(path) || isDocument(path) || isMedia(path)

/** A path with `.` and `..` segments resolved and separators unified. */
export function normalizePath(path: string): string {
  const absolute = path.startsWith('/') || path.startsWith('\\')
  const out: string[] = []
  for (const part of path.split(/[\\/]+/)) {
    if (part === '' || part === '.') continue
    if (part === '..' && out.length && out[out.length - 1] !== '..') out.pop()
    else if (part !== '..' || !absolute) out.push(part)
  }
  return (absolute ? '/' : '') + out.join('/')
}

export const isGeneratedPath = (path: string): boolean => GENERATED.test(normalizePath(path))

/** Whether a path, or any path-like word of a command, reaches the engine state. */
export function touchesState(text: string): boolean {
  if (STATE.test(text)) return true
  return text
    .split(/[\s'"`;|&()<>=]+/)
    .some(word => word.includes('..') && STATE.test(normalizePath(word)))
}

export const hasToken = (text: string): boolean => TOKEN.test(text)

/** The distinct pseudonym tokens in a text, in order of appearance. */
export const tokensIn = (text: string): string[] => [...new Set(text.match(new RegExp(TOKEN.source, 'g')) ?? [])]

/** The data files and text documents a command names. */
export const dataPathsIn = (command: string): string[] => pathsIn(command, PATH_IN_COMMAND)

function pathsIn(command: string, pattern: RegExp): string[] {
  const found: string[] = []
  for (const m of command.matchAll(pattern)) {
    const path = m[2] ?? m[3]
    if (path && !found.includes(path)) found.push(path)
  }
  return found
}

function resultTexts(content: unknown): string[] {
  if (typeof content === 'string') return [content]
  if (!Array.isArray(content)) return []
  return content.filter(b => b?.type === 'text').map(b => String(b.text))
}

/** Every text the model reads in a row's content, in order. */
export function textsOf(content: Content): string[] {
  if (typeof content === 'string') return [content]
  const out: string[] = []
  for (const b of content) {
    if (b.type === 'text') out.push(String(b.text))
    else if (b.type === 'tool_result') out.push(...resultTexts(b.content))
  }
  return out
}

/** The same content with its texts replaced, in the order textsOf read them. */
export function withTexts(content: Content, texts: readonly string[]): Content {
  let i = 0
  const next = () => texts[i++] ?? ''
  if (typeof content === 'string') return next()
  return content.map(b => {
    if (b.type === 'text') return { ...b, text: next() }
    if (b.type !== 'tool_result') return b
    if (typeof b.content === 'string') return { ...b, content: next() }
    if (!Array.isArray(b.content)) return b
    return { ...b, content: b.content.map(x => (x?.type === 'text' ? { ...x, text: next() } : x)) }
  })
}

const MEDIA_IN_COMMAND = new RegExp(
  PATH_IN_COMMAND.source.split(DATA_IN_COMMAND).join('png|jpe?g|gif|webp|bmp|tiff?|heic|pdf'), 'gi')

/** The images and PDFs a command names. */
export const mediaPathsIn = (command: string): string[] => pathsIn(command, MEDIA_IN_COMMAND)

const isMediaBlock = (b: Block | undefined): boolean => b?.type === 'image' || b?.type === 'document'

/** Every image and document block in a row, those inside tool results included, in order. */
export function mediaOf(content: Content): Block[] {
  if (typeof content === 'string') return []
  return content.flatMap(b => {
    if (isMediaBlock(b)) return [b]
    if (b.type === 'tool_result' && Array.isArray(b.content)) return (b.content as Block[]).filter(isMediaBlock)
    return []
  })
}

export type MediaVerdict = { keep: boolean; note?: string }
const UNCHECKED = '[deid-guard: an image or document was withheld because it could not be checked]'

/** The content without the media the engine refused, each replaced by its note. No verdict means refused. */
export function withMedia(content: Content, verdicts: readonly MediaVerdict[]): Content {
  if (typeof content === 'string') return content
  let i = 0
  const judge = (b: Block): Block => {
    if (!isMediaBlock(b)) return b
    const verdict = verdicts[i++]
    return verdict?.keep === true ? b : { type: 'text', text: verdict?.note ?? UNCHECKED }
  }
  return content.map(b =>
    b.type === 'tool_result' && Array.isArray(b.content) ? { ...b, content: (b.content as Block[]).map(judge) } : judge(b),
  )
}
