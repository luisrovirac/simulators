"""Registro de comandos."""
COMMANDS = {}
HELP = {}
AREAS = {}


def command(*names, help="", area="Linux / shell", usage=""):
    def deco(fn):
        for n in names:
            COMMANDS[n] = fn
        HELP[names[0]] = (help, usage)
        AREAS.setdefault(area, []).append(names[0])
        fn._names = names
        return fn
    return deco


def load_all():
    from . import linux, system, net, kubectl, kubetools, docker, gitcmd, ci, lang, mysql, mongo, redis, rabbit, obs, cloud, training  # noqa
    from . import aws, platops, iac, openshift, rhel, datatools, devtools  # noqa
