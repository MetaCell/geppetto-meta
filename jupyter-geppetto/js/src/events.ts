/**
 * Minimal stand-in for the jQuery event hub the classic notebook exposed as
 * `IPython.notebook.events`. Event names keep their classic `name.Namespace` form.
 */
export type LegacyEventHandler = (
  event: { type: string; namespace: string },
  data?: any
) => void;

export class LegacyEvents {
  on(name: string, handler: LegacyEventHandler): this {
    const handlers = this._handlers.get(name) ?? [];
    handlers.push(handler);
    this._handlers.set(name, handlers);
    return this;
  }

  one(name: string, handler: LegacyEventHandler): this {
    const once: LegacyEventHandler = (event, data) => {
      this.off(name, once);
      handler(event, data);
    };
    return this.on(name, once);
  }

  off(name: string, handler?: LegacyEventHandler): this {
    if (!handler) {
      this._handlers.delete(name);
      return this;
    }
    const handlers = this._handlers.get(name);
    if (handlers) {
      this._handlers.set(
        name,
        handlers.filter(registered => registered !== handler)
      );
    }
    return this;
  }

  trigger(name: string, data?: any): this {
    const [type, namespace = ''] = name.split('.');
    for (const handler of [...(this._handlers.get(name) ?? [])]) {
      try {
        handler({ type, namespace }, data);
      } catch (error) {
        console.error(`Error in the handler of ${name}`, error);
      }
    }
    return this;
  }

  private _handlers = new Map<string, LegacyEventHandler[]>();
}
