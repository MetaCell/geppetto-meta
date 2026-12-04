import { KernelMessage } from '@jupyterlab/services';

import type { KernelBridge } from './bridge';

/**
 * Facade of the `IPython` global of the classic notebook (Notebook < 7).
 *
 * Geppetto applications reached into the notebook iframe through that global. This facade
 * implements the parts they use on top of the Notebook 7 / JupyterLab kernel connection:
 *
 *  - `IPython.notebook.kernel.execute(code, callbacks, options)`, `kernel.id`
 *  - `IPython.notebook.restart_kernel()`
 *  - `IPython.notebook.events.on(...)` for the kernel lifecycle and `execution_request.Kernel`
 *  - `IPython.utils.fixConsole(text)`
 */

/** Callbacks accepted by the classic `kernel.execute` */
interface ILegacyCallbacks {
  shell?: { reply?: (msg: any) => void };
  iopub?: {
    output?: (msg: any) => void;
    status?: (msg: any) => void;
    clear_output?: (msg: any) => void;
  };
}

/** Message types the classic notebook delivered to the `iopub.output` callback */
const OUTPUT_MESSAGES = new Set([
  'stream',
  'display_data',
  'update_display_data',
  'execute_result',
  'error'
]);

/** The classic notebook exposed the type and id of a message at its top level */
function toLegacyMessage(msg: KernelMessage.IMessage): any {
  return { ...msg, msg_type: msg.header.msg_type, msg_id: msg.header.msg_id };
}

export function createLegacyIPython(bridge: KernelBridge): any {
  const kernel = {
    get id(): string | undefined {
      return bridge.kernel?.id;
    },
    get name(): string | undefined {
      return bridge.kernel?.name;
    },

    /**
     * Runs code in the kernel and returns the id of the request, found as
     * `parent_header.msg_id` in the messages passed to the callbacks.
     * As in the classic notebook, the execution is silent unless the options say otherwise.
     * Other options are sent along in the content of the request.
     */
    execute(
      code: string,
      callbacks?: ILegacyCallbacks,
      options?: { [key: string]: unknown }
    ): string {
      const connection = bridge.kernel;
      if (!connection) {
        throw new Error('The notebook kernel is not available');
      }
      const content: any = {
        code,
        silent: true,
        store_history: false,
        user_expressions: {},
        allow_stdin: false,
        ...options
      };
      const future = connection.requestExecute(content);
      future.onIOPub = msg => {
        const type = msg.header.msg_type;
        if (OUTPUT_MESSAGES.has(type)) {
          callbacks?.iopub?.output?.(toLegacyMessage(msg));
        } else if (type === 'status') {
          callbacks?.iopub?.status?.(toLegacyMessage(msg));
        } else if (type === 'clear_output') {
          callbacks?.iopub?.clear_output?.(toLegacyMessage(msg));
        }
      };
      future.onReply = msg => {
        callbacks?.shell?.reply?.(toLegacyMessage(msg));
      };
      return future.msg.header.msg_id;
    },

    restart(): Promise<void> {
      return bridge.restartKernel();
    },

    interrupt(): Promise<void> {
      const connection = bridge.kernel;
      return connection ? connection.interrupt() : Promise.resolve();
    }
  };

  return {
    notebook: {
      /** null until the kernel is available, as in the classic notebook */
      get kernel(): typeof kernel | null {
        return bridge.kernel ? kernel : null;
      },
      events: bridge.events,
      restart_kernel(_options?: unknown): Promise<void> {
        return bridge.restartKernel();
      },
      _fully_loaded: true
    },
    utils: { fixConsole }
  };
}

const ANSI_COLORS = [
  '#3e424d',
  '#e75c58',
  '#00a250',
  '#ddb62b',
  '#208ffb',
  '#d160c4',
  '#60c6c8',
  '#c5c1b4'
];
const ANSI_BRIGHT_COLORS = [
  '#282c36',
  '#b22b31',
  '#007427',
  '#b27d12',
  '#0065ca',
  '#a03196',
  '#258f8f',
  '#a1a6b2'
];

/**
 * Converts the text of a kernel traceback to HTML: escapes the markup, renders the ANSI colors
 * and applies the carriage returns.
 */
export function fixConsole(text: string): string {
  const lines = String(text)
    .replace(/\r\n/g, '\n')
    .split('\n')
    .map(line => line.slice(line.lastIndexOf('\r') + 1));
  const escaped = lines
    .join('\n')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  let open = false;
  let bold = false;
  let color: string | null = null;
  // eslint-disable-next-line no-control-regex
  const html = escaped.replace(/\x1b\[([0-9;]*)m/g, (_match, codes: string) => {
    for (const code of codes === '' ? [0] : codes.split(';').map(Number)) {
      if (code === 0) {
        bold = false;
        color = null;
      } else if (code === 1) {
        bold = true;
      } else if (code === 22) {
        bold = false;
      } else if (code === 39) {
        color = null;
      } else if (code >= 30 && code <= 37) {
        color = ANSI_COLORS[code - 30];
      } else if (code >= 90 && code <= 97) {
        color = ANSI_BRIGHT_COLORS[code - 90];
      }
    }
    const close = open ? '</span>' : '';
    open = bold || color !== null;
    if (!open) {
      return close;
    }
    const style =
      (color ? `color:${color};` : '') + (bold ? 'font-weight:bold;' : '');
    return `${close}<span style="${style}">`;
  });
  // eslint-disable-next-line no-control-regex
  return html.replace(/\x1b\[[0-9;?]*[A-Za-z]/g, '') + (open ? '</span>' : '');
}
