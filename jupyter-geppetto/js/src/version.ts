/** Name of this lab extension, as declared in package.json */
export const EXTENSION_NAME = '@metacell/jupyter-geppetto';

/** Module name the Python widgets declare as `_model_module` */
export const MODULE_NAME = 'jupyter_geppetto';

/**
 * Version the widget models are registered with. It has to be kept equal to the version in
 * package.json and in jupyter_geppetto/_version.py: tests/test_version.py checks it.
 */
export const MODULE_VERSION = '2.0.0';
