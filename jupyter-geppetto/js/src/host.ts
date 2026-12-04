/**
 * The Geppetto application embedding this notebook in an iframe.
 *
 * The notebook and the application are served by the same Jupyter server, so the application
 * window is directly reachable from the notebook page.
 */
export interface IGeppettoHost {
  /** Geppetto global of the application (`initGeppetto` in geppetto-meta-client) */
  GEPPETTO: any;
  /** Compatibility facade of the classic notebook global */
  IPython?: any;
  /** Kernel bridge API */
  GeppettoJupyter?: any;
}

/**
 * Returns the window of the Geppetto application embedding this page, or null when the page is
 * not embedded by a Geppetto application of the same origin.
 */
export function getGeppettoHost(): IGeppettoHost | null {
  try {
    if (window.parent === window) {
      return null;
    }
    const host = window.parent as unknown as IGeppettoHost;
    return host.GEPPETTO ? host : null;
  } catch (error) {
    // Reading a property of a cross origin parent throws
    return null;
  }
}
