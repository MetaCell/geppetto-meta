import {
  JupyterFrontEnd,
  JupyterFrontEndPlugin
} from '@jupyterlab/application';
import { INotebookTracker } from '@jupyterlab/notebook';
import { IJupyterWidgetRegistry } from '@jupyter-widgets/base';

import { KernelBridge } from './bridge';
import { ComponentSync } from './componentSync';
import { getGeppettoHost } from './host';
import { EXTENSION_NAME, MODULE_NAME, MODULE_VERSION } from './version';

/** Class set on the body of a notebook page embedded in a Geppetto application */
const EMBEDDED_CLASS = 'geppetto-embedded';
/** Class showing the Jupyter interface hidden by the embedded mode */
const SHOW_CHROME_CLASS = 'geppetto-show-chrome';

const TOGGLE_CHROME_COMMAND = 'jupyter-geppetto:toggle-chrome';

/**
 * Shares the notebook kernel with the Geppetto application embedding the notebook.
 */
const bridge: JupyterFrontEndPlugin<void> = {
  id: `${EXTENSION_NAME}:bridge`,
  description:
    'Shares the notebook kernel with the Geppetto application embedding the notebook',
  autoStart: true,
  requires: [INotebookTracker],
  activate: (_app: JupyterFrontEnd, tracker: INotebookTracker): void => {
    const host = getGeppettoHost();
    if (host) {
      new KernelBridge(host, tracker).start();
    }
  }
};

/**
 * Registers the models of the widgets defined by the jupyter_geppetto Python package.
 */
const widgets: JupyterFrontEndPlugin<void> = {
  id: `${EXTENSION_NAME}:widgets`,
  description: 'Widget models synchronizing Geppetto components with Python',
  autoStart: true,
  requires: [IJupyterWidgetRegistry],
  activate: (_app: JupyterFrontEnd, registry: IJupyterWidgetRegistry): void => {
    registry.registerWidget({
      name: MODULE_NAME,
      version: MODULE_VERSION,
      exports: { ComponentSync }
    });
  }
};

/**
 * Hides the Jupyter interface around the notebook when it is embedded in a Geppetto application.
 */
const embedded: JupyterFrontEndPlugin<void> = {
  id: `${EXTENSION_NAME}:embedded`,
  description:
    'Hides the Jupyter interface when the notebook is embedded in a Geppetto application',
  autoStart: true,
  activate: (app: JupyterFrontEnd): void => {
    if (!getGeppettoHost()) {
      return;
    }
    document.body.classList.add(EMBEDDED_CLASS);
    app.commands.addCommand(TOGGLE_CHROME_COMMAND, {
      label: 'Show/Hide the Jupyter Interface',
      execute: () => {
        document.body.classList.toggle(SHOW_CHROME_CLASS);
        // Lets the layout take the space back
        window.dispatchEvent(new Event('resize'));
      }
    });
    app.commands.addKeyBinding({
      command: TOGGLE_CHROME_COMMAND,
      keys: ['Ctrl `'],
      selector: 'body'
    });
  }
};

export default [bridge, widgets, embedded];
