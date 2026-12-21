from fetch4 import *
paths=[s for s in info('SEC2B')[2]if '/SBOM/'in s and 'spdx.json'in s and 'ContainerImage/'not in s and not s.startswith(('C-NP/','C++'))]
if __name__=='__main__':run([url('SEC2B',s)for s in paths])
