'''
Settings for the module. Change right after importing, if needed.
'''

# The path of the geppetto client. Relative path is from the application root
geppetto_webapp_file = 'GeppettoConfiguration.json'

# The path of the template. It should be relative to the webapp path
template_path = 'build/geppetto.vm'
# The path of the Jupyter notebook file
notebook_path = 'notebook.ipynb'
# Server host pattern
host_pattern = '.*$'

webapp_root_paths = ['/geppetto']

home_page = '/geppetto'

# Context paths of the frontend (contextPath in GeppettoConfiguration.json). The frontend loads from there the
# files emitted by its build (images, fonts, code chunks), so the web client is served under them as well.
context_paths = ['org.geppetto.frontend']

# Routes are mounted at the base url of the Jupyter server. Set to True to restore the 1.x behaviour, where
# all the routes are also added under any path preceding the home page in a request: it served the context
# path above. @deprecated
dynamic_base_path = False

geppetto_servlet_path_name = 'GeppettoServlet'


debug = False


class websocket:
    compression_enabled = False
    min_message_length_for_compression = 200


