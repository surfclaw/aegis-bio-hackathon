# AEGIS-BIO — P1 UART + P2 SPI build/demo
SHELL := /bin/bash

.PHONY: fw fw-spi fw-spi-b1 constants demo demo-spi demo-mc sim-p5 fw12 v12 judge-demo fault-isolation full-regression clean

constants:
	python3 tools/gen_constants.py

fw: constants
	cd sw && python3 -m ziglang build "-Dmodule=aegis_uart"

fw-spi: constants
	cd sw && python3 -m ziglang build "-Dmodule=aegis_spi"

demo: fw
	python3 host/gen_scenarios.py all

demo-spi: fw-spi
	python3 host/gen_spi_scenarios.py all

fw-spi-b1: constants
	cd sw && python3 -m ziglang build "-Dmodule=aegis_spi_b1"

demo-mc: fw fw-spi-b1
	python3 host/gen_mc_scenarios.py

sim-p5:
	./tools/build_sim_p5.sh

fw12:
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_uart"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_spi"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_mut_discard_skip"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_mut_txn_id"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_mut_cancel_ignored"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_mut_fc_consume"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_mut_magic_bypass"
	cd sw && python3 -m ziglang build "-Dmodule=aegis12_mut_relatch"

v12: sim-p5 fw12
	python3 -m unittest discover -s host/v12
	python3 host/v12/run_v12.py

judge-demo:
	./tools/judge_demo.sh

full-regression:
	./tools/full_regression.sh

clean:
	rm -rf sw/.zig-cache sw/zig-out sw/aegis_uart/aegis_uart.{bin,dis,rs} sw/aegis_spi/aegis_spi.{bin,dis,rs}

# P5.6: fail-closed recovery regression (about 3 minutes, simulation only)
fault-isolation:
	./tools/p5_6/fault_isolation_demo.sh
