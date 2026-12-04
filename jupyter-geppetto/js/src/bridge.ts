import { ISessionContext } from '@jupyterlab/apputils';
import { INotebookTracker, NotebookPanel } from '@jupyterlab/notebook';
import { Kernel, KernelMessage } from '@jupyterlab/services';

import { LegacyEvents } from './events';
import { IGeppettoHost } from './host';
import { createLegacyIPython } from './legacy';
import { MODULE_VERSION } from './version';

/** Makes the names the applications use in their Python commands available in the kernel */
export const BOOTSTRAP_CODE =
  'from jupyter_geppetto import synchronization, utils, synchronization as jupyter_geppetto';

/** Geppetto event telling the application that the kernel can be used */
export const READY_EVENT = 'jupyter_geppetto_extension_ready';

export interface IExecuteOptions {
  /** Run as quietly as possible: no output is broadcast and no result is produced */
  silent?: boolean;
  /** Count the execution in the notebook history (it increments the cell counter) */
  storeHistory?: boolean;
  stopOnError?: boolean;
  /** Called with every output message of the execution */
  onOutput?: (msg: KernelMessage.IIOPubMessage) => void;
}

export interface IExecuteResult {
  status: 'ok';
  executionCount: number | null;
  /** Mime bundle of the result of the last expression, if any */
  data?: { [mimeType: string]: unknown };
}

/** Rejection value of {@link KernelBridge.execute} */
export interface IExecuteError {
  status: 'error' | 'abort' | 'aborted';
  ename?: string;
  evalue?: string;
  traceback?: string[];
}

/** Classic notebook event fired for each kernel status */
const STATUS_EVENTS: { [status: string]: string } = {
  starting: 'kernel_starting.Kernel',
  restarting: 'kernel_restarting.Kernel',
  autorestarting: 'kernel_autorestarting.Kernel',
  dead: 'kernel_dead.Kernel'
};

/** Classic notebook event fired for each connection status */
const CONNECTION_EVENTS: { [status: string]: string } = {
  connecting: 'kernel_reconnecting.Kernel',
  connected: 'kernel_connected.Kernel',
  disconnected: 'kernel_disconnected.Kernel'
};

/**
 * Shares the kernel of the notebook with the Geppetto application embedding the notebook page.
 *
 * Once the kernel is ready it publishes on the application window:
 *  - `GeppettoJupyter`: the API to run code in the kernel;
 *  - `IPython`: a facade of the classic notebook global covering what Geppetto applications use,
 *    so that they work unchanged;
 * then triggers the `jupyter_geppetto_extension_ready` Geppetto event.
 */
export class KernelBridge {
  constructor(host: IGeppettoHost, tracker: INotebookTracker) {
    this._host = host;
    this._tracker = tracker;
    this._legacy = createLegacyIPython(this);
    const bridge = this;
    this._api = {
      version: MODULE_VERSION,
      get kernelId(): string | null {
        return bridge.kernel?.id ?? null;
      },
      get kernelStatus(): string {
        return bridge.kernel?.status ?? 'unknown';
      },
      execute: (code: string, options?: IExecuteOptions) =>
        bridge.execute(code, options),
      restartKernel: () => bridge.restartKernel(),
      onKernelRestart: (callback: () => void) =>
        bridge.onKernelRestart(callback)
    };
  }

  /** Events of the classic notebook, exposed as `IPython.notebook.events` */
  readonly events = new LegacyEvents();

  /** Kernel of the notebook, null when there is none */
  get kernel(): Kernel.IKernelConnection | null {
    return this._sessionContext?.session?.kernel ?? null;
  }

  start(): void {
    this._tracker.forEach(panel => this._attach(panel));
    this._tracker.widgetAdded.connect((_, panel) => this._attach(panel));
    window.addEventListener('pagehide', () => this._unpublish());
  }

  /** Runs code in the kernel. The outputs do not appear in the notebook. */
  async execute(
    code: string,
    options: IExecuteOptions = {}
  ): Promise<IExecuteResult> {
    const kernel = this.kernel;
    if (!kernel) {
      throw new Error('The notebook kernel is not available');
    }
    const future = kernel.requestExecute({
      code,
      silent: options.silent ?? false,
      store_history: options.storeHistory ?? false,
      stop_on_error: options.stopOnError ?? true,
      allow_stdin: false
    });
    let data: { [mimeType: string]: unknown } | undefined;
    future.onIOPub = msg => {
      if (KernelMessage.isExecuteResultMsg(msg)) {
        data = msg.content.data;
      }
      options.onOutput?.(msg);
    };
    const reply = await future.done;
    const content = reply.content;
    if (content.status !== 'ok') {
      const failure: IExecuteError = { status: content.status };
      if (content.status === 'error') {
        failure.ename = content.ename;
        failure.evalue = content.evalue;
        failure.traceback = content.traceback;
      }
      throw failure;
    }
    return { status: 'ok', executionCount: content.execution_count, data };
  }

  async restartKernel(): Promise<void> {
    if (!this._sessionContext) {
      throw new Error('The notebook is not available');
    }
    await this._sessionContext.restartKernel();
  }

  /**
   * Registers a function called when the kernel was restarted or replaced and is usable again.
   * The state of the previous kernel is lost: the application has to set it up again.
   * Returns the function removing the registration.
   */
  onKernelRestart(callback: () => void): () => void {
    this._restartListeners.add(callback);
    return () => {
      this._restartListeners.delete(callback);
    };
  }

  /** The first notebook of the page is the one shared with the application */
  private _attach(panel: NotebookPanel): void {
    if (this._sessionContext) {
      return;
    }
    const sessionContext = panel.sessionContext;
    this._sessionContext = sessionContext;
    sessionContext.kernelChanged.connect(this._onKernelChanged, this);
    sessionContext.statusChanged.connect(this._onStatusChanged, this);
    sessionContext.connectionStatusChanged.connect(
      this._onConnectionStatusChanged,
      this
    );
    panel.disposed.connect(() => this._unpublish());
    void this._connect(sessionContext);
  }

  private async _connect(sessionContext: ISessionContext): Promise<void> {
    await sessionContext.ready;
    const kernel = await this._whenKernel(sessionContext);
    this._watchRequests(kernel);
    await this._bootstrap();
    this._publish();
    this._host.GEPPETTO.trigger(READY_EVENT);
  }

  private _whenKernel(
    sessionContext: ISessionContext
  ): Promise<Kernel.IKernelConnection> {
    const kernel = sessionContext.session?.kernel;
    if (kernel) {
      return Promise.resolve(kernel);
    }
    return new Promise(resolve => {
      const onChange = (
        _: ISessionContext,
        change: { newValue: Kernel.IKernelConnection | null }
      ) => {
        if (change.newValue) {
          sessionContext.kernelChanged.disconnect(onChange);
          resolve(change.newValue);
        }
      };
      sessionContext.kernelChanged.connect(onChange);
    });
  }

  private async _bootstrap(): Promise<void> {
    const kernel = this.kernel;
    if (!kernel) {
      return;
    }
    await kernel.info;
    const reply = await kernel.requestExecute({
      code: BOOTSTRAP_CODE,
      silent: true,
      store_history: false,
      stop_on_error: true,
      allow_stdin: false
    }).done;
    if (reply.content.status !== 'ok') {
      console.error(
        'Geppetto: the jupyter_geppetto package could not be imported in the notebook kernel',
        reply.content
      );
    }
  }

  private _publish(): void {
    this._host.IPython = this._legacy;
    this._host.GeppettoJupyter = this._api;
    this._published = true;
  }

  private _unpublish(): void {
    if (!this._published) {
      return;
    }
    this._published = false;
    try {
      if (this._host.IPython === this._legacy) {
        delete this._host.IPython;
      }
      if (this._host.GeppettoJupyter === this._api) {
        delete this._host.GeppettoJupyter;
      }
    } catch (error) {
      // The application window is gone
    }
  }

  /** Relays the execution requests of any origin, cells included, as the classic notebook did */
  private _watchRequests(kernel: Kernel.IKernelConnection | null): void {
    if (this._watched === kernel) {
      return;
    }
    if (this._watched && !this._watched.isDisposed) {
      this._watched.anyMessage.disconnect(this._onAnyMessage, this);
    }
    this._watched = kernel;
    kernel?.anyMessage.connect(this._onAnyMessage, this);
  }

  private _onAnyMessage(
    _: Kernel.IKernelConnection,
    args: Kernel.IAnyMessageArgs
  ): void {
    if (
      args.direction === 'send' &&
      args.msg.header.msg_type === 'execute_request'
    ) {
      this.events.trigger('execution_request.Kernel', {
        kernel: this._legacy.notebook.kernel,
        content: args.msg.content
      });
    }
  }

  private _onKernelChanged(
    _: ISessionContext,
    change: { newValue: Kernel.IKernelConnection | null }
  ): void {
    this._watchRequests(change.newValue);
    if (change.newValue) {
      this.events.trigger('kernel_created.Kernel', this._eventData());
      if (this._published) {
        // Another kernel replaced the one shared so far
        this._restarting = true;
        void this._onKernelRestarted();
      }
    }
  }

  private _onStatusChanged(_: ISessionContext, status: Kernel.Status): void {
    const changed = status !== this._status;
    this._status = status;
    if (status === 'restarting' || status === 'autorestarting') {
      // Reported more than once during a restart, by the session and by its kernel
      if (!this._restarting) {
        this._restarting = true;
        this.events.trigger(STATUS_EVENTS[status], this._eventData());
      }
      return;
    }
    if (changed && STATUS_EVENTS[status]) {
      this.events.trigger(STATUS_EVENTS[status], this._eventData());
    }
    // While the session restarts its kernel, the kernel going away can still report to be idle
    if (
      status === 'idle' &&
      this._restarting &&
      !this._sessionContext?.isRestarting
    ) {
      void this._onKernelRestarted();
    }
  }

  private _onConnectionStatusChanged(
    _: ISessionContext,
    status: Kernel.ConnectionStatus
  ): void {
    const event = CONNECTION_EVENTS[status];
    if (event) {
      this.events.trigger(event, this._eventData());
    }
  }

  /**
   * The kernel was restarted or replaced: sets it up again and tells the application.
   * Does nothing until the bridge is published, as the first set up is done by _connect.
   */
  private async _onKernelRestarted(): Promise<void> {
    if (!this._published || this._recovering) {
      return;
    }
    this._recovering = true;
    try {
      await this._bootstrap();
    } catch (error) {
      // The kernel went away again, the restart is not over: tried again when it is next idle
      return;
    } finally {
      this._recovering = false;
    }
    this._restarting = false;
    this.events.trigger('kernel_ready.Kernel', this._eventData());
    for (const callback of [...this._restartListeners]) {
      try {
        callback();
      } catch (error) {
        console.error('Error in a kernel restart listener', error);
      }
    }
  }

  private _eventData(): { kernel: any } {
    return { kernel: this._legacy.notebook.kernel };
  }

  private _host: IGeppettoHost;
  private _tracker: INotebookTracker;
  private _legacy: any;
  private _api: any;
  private _sessionContext: ISessionContext | null = null;
  private _watched: Kernel.IKernelConnection | null = null;
  private _published = false;
  private _restarting = false;
  private _recovering = false;
  private _status: Kernel.Status | null = null;
  private _restartListeners = new Set<() => void>();
}
