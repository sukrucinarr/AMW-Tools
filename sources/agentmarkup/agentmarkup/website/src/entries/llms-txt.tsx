import { prerenderPage } from '../entry-render'
import LlmsTxt from '../pages/LlmsTxt'

export function prerender() {
  return prerenderPage(LlmsTxt)
}

if (typeof document !== 'undefined') {
  void import('../entry-client').then(({ mountPage }) => {
    mountPage(LlmsTxt)
  })
}
