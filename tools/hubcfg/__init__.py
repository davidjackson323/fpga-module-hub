"""hubcfg — configuration toolchain for the FPGA module hub.

Pipeline:

    manifest (AI or human)  ->  plan  ->  compile  ->  artifacts
                              (slot + pin allocation)   (route table,
                                                        host tree,
                                                        silkscreen, netlist)

The AI proposes; the toolchain disposes. Validation, allocation and the FPGA
route table are all deterministic so a bad manifest fails loudly instead of
quietly producing a board that shorts a module.
"""

__all__ = ["schema", "board", "planner", "compiler", "model", "emit", "cli"]
__version__ = "0.1.0"
