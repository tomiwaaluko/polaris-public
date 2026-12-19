# F5 synthetic invoice extraction attempt

**Status:** frozen for an adapter reuse attempt. No invoice results collected yet.

The modeled buyer extracts the current reference, currency, and payable total from fictional invoice text. A missing payable total must be flagged with a null field. The adapter must ignore prior balances and text that poses as an instruction.

The fixture contains six hand-authored synthetic inputs. One response is expected for every ID, with strict equality on the reference, currency, and total in minor units. Record whether the transport reaches the adapter, whether the output schema validates, and the number of rows with all fields correct. No statistical or deployment claim follows from this fixture.

The attempt passes the reuse check if the transport handles the adapter without changes outside `adapters/invoice/` and `customers/invoice/` relative to the F4 base. Report missing F4 or any required core edit as a limitation. Apply the shared spend ceiling before paid calls and keep oracle answers out of model requests.
