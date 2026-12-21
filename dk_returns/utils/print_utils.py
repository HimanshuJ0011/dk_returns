import base64
import io


def barcode_data_uri(value: str) -> str:
	"""Code128 barcode as an SVG data URI, for print formats (works in PDF too)."""
	from barcode import Code128
	from barcode.writer import SVGWriter

	buf = io.BytesIO()
	Code128(str(value), writer=SVGWriter()).write(
		buf, options={"write_text": False, "module_height": 8.0, "module_width": 0.25, "quiet_zone": 1.0}
	)
	return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()
