import { WidgetModel } from '@jupyter-widgets/base';

import { getGeppettoHost } from './host';
import { MODULE_NAME, MODULE_VERSION } from './version';

/**
 * Front end side of `jupyter_geppetto.synchronization.ComponentSync`: keeps the value of a
 * component of the Geppetto application in sync with a Python attribute.
 *
 * The model has no view. On `connect` it finds its component in `GEPPETTO.ComponentFactory`
 * (components register themselves there, see PythonControlledCapability) and gives it the
 * function sending values to Python; values coming from Python are set in the component state.
 */
export class ComponentSync extends WidgetModel {
  static model_name = 'ComponentSync';
  static model_module = MODULE_NAME;
  static model_module_version = MODULE_VERSION;

  defaults(): any {
    return {
      ...super.defaults(),
      _model_name: ComponentSync.model_name,
      _model_module: ComponentSync.model_module,
      _model_module_version: ComponentSync.model_module_version,
      value: undefined,
      parent: null,
      componentType: undefined
    };
  }

  initialize(attributes: any, options: any): void {
    super.initialize(attributes, options);
    this.on('msg:custom', this.handleCustomMessages, this);
    this.on('change:value', this.handleValueChange, this);
  }

  /** Propagates a value of the component to Python */
  syncValueWithPython(value: unknown): void {
    const jsonValue = JSON.stringify(value);
    this.set('value', jsonValue);
    this.save_changes();
    this.send({ event: 'sync_value', value: jsonValue });
  }

  getParameters(parameters: any): any {
    parameters['id'] = this.get('id');
    parameters['name'] = this.get('widget_name');
    parameters['value'] = this.get('value');
    parameters['syncValueWithPython'] = this.syncValueWithPython.bind(this);
    parameters['isStateless'] = true;
    parameters['read_only'] = false;
    return parameters;
  }

  createComponent(componentItem: any, parameters: any, container: any): any {
    const component = getGeppettoHost()?.GEPPETTO.ComponentFactory._addComponent(
      componentItem,
      this.get('componentType'),
      this.getParameters(parameters),
      container,
      undefined,
      this.get('embedded') === false
    );
    this._component = component;
    return component;
  }

  /** A value arrived from Python */
  handleValueChange(model: WidgetModel, jsonValue: string | undefined): void {
    let value: any = '';
    if (jsonValue !== undefined && jsonValue !== null && jsonValue !== '') {
      value = JSON.parse(jsonValue);
    }
    const parent = model.get('parent');
    if (parent !== null && parent !== undefined) {
      parent.forceRender();
    } else if (this._component && this._component._isMounted === true) {
      const state = this._component.state;
      if (state.value !== value || state.searchText !== value) {
        this._component.setState({
          value: value,
          searchText: value,
          // eslint-disable-next-line eqeqeq
          checked: value || value == 'True'
        });
      }
    }
  }

  handleCustomMessages(msg: { type?: string }): void {
    if (msg.type === 'connect') {
      const factory = getGeppettoHost()?.GEPPETTO.ComponentFactory;
      const component = factory?.getComponentById(
        this.get('componentType'),
        this.get('id')
      );
      // this could be undefined if we are in the middle of a rename
      if (component !== undefined && component !== null) {
        component.setSyncValueWithPythonHandler(
          this.syncValueWithPython.bind(this)
        );
        this._component = component;
      }
    } else if (msg.type === 'disconnect') {
      this.off('msg:custom', this.handleCustomMessages, this);
      this.off('change:value', this.handleValueChange, this);
      // this could be undefined if we are in the middle of a rename
      if (this._component) {
        this._component.setSyncValueWithPythonHandler(null);
        this._component = null;
      }
    }
  }

  // No initializer: it would run after the model constructor, which calls initialize
  private _component: any;
}
