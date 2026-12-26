import copy
import unittest
from packing_engine.verify import verify_witness, verify_instance, compare_bound


class ExactVerifierTests(unittest.TestCase):
    def square_circles(self):
        return {"family": "circles_in_square", "n": 2, "container": {"side": "4"},
                "objects": [{"x": "1", "y": "1", "r": "1"}, {"x": "3", "y": "1", "r": "1"}]}

    def test_exact_tangency_and_exhaustive_pairs(self):
        result = verify_witness(self.square_circles())
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["checks"]["object_pairs"], 1)

    def test_arbitrarily_tiny_overlap_rejected(self):
        w = self.square_circles()
        w["objects"][1]["x"] = "2.9999999999999999999999999999999999999999999999999"
        self.assertFalse(verify_witness(w)["valid"])

    def test_arbitrarily_tiny_escape_rejected(self):
        w = self.square_circles()
        w["objects"][0]["y"] = "0.9999999999999999999999999999999999999999999999999"
        self.assertFalse(verify_witness(w)["valid"])

    def test_float_geometry_rejected(self):
        w = self.square_circles()
        w["objects"][0]["x"] = 1.0
        self.assertFalse(verify_witness(w)["valid"])

    def test_wrong_radius_and_count_rejected(self):
        w = self.square_circles()
        w["objects"][0]["r"] = "0.5"
        self.assertFalse(verify_witness(w)["valid"])
        w = self.square_circles()
        w["n"] = 1
        self.assertFalse(verify_witness(w)["valid"])

    def test_circle_container_negative_clearance_rejected(self):
        w = {"family": "circles_in_circle", "n": 1, "container": {"radius": "0.5"},
             "objects": [{"x": "0", "y": "0", "r": "1"}]}
        self.assertFalse(verify_witness(w)["valid"])
        w["container"]["radius"] = "1"
        self.assertTrue(verify_witness(w)["valid"])

    def test_prescribed_heterogeneous_radii(self):
        w = {"family": "heterogeneous_circles_in_circle", "n": 2,
             "container": {"radius": "4"}, "prescribed_radii": ["1", "2"],
             "objects": [{"x": "-2", "y": "0", "r": "1"}, {"x": "1", "y": "0", "r": "2"}]}
        self.assertTrue(verify_witness(w)["valid"])
        del w["prescribed_radii"]
        self.assertFalse(verify_witness(w)["valid"])

    def test_square_sat_tangency_overlap_and_rotation(self):
        w = {"family": "squares_in_square", "n": 2, "container": {"side": "2"},
             "objects": [{"x": "0", "y": "0"}, {"x": "1", "y": "0"}]}
        self.assertTrue(verify_witness(w)["valid"])
        w["objects"][1]["x"] = "0.999999999999999999999999"
        self.assertFalse(verify_witness(w)["valid"])
        w["objects"][1] = {"x": "2", "y": "2", "rotation": {"cos": "0", "sin": "1"}}
        self.assertFalse(verify_witness(w)["valid"])
        w["objects"][1] = {"x": "2", "y": "1", "rotation": {"cos": "0", "sin": "1"}}
        self.assertTrue(verify_witness(w)["valid"])
        w["objects"][1]["rotation"] = {"cos": "0.6", "sin": "0.8000000000000001"}
        self.assertFalse(verify_witness(w)["valid"])

    def test_nonconvex_compound(self):
        w = {"family": "polygons_in_square", "shape": "L_tromino", "n": 2,
             "container": {"side": "4"}, "objects": [{"x": "0", "y": "0"}, {"x": "2", "y": "0"}]}
        self.assertTrue(verify_witness(w)["valid"])
        w["objects"][1]["x"] = "1"
        self.assertFalse(verify_witness(w)["valid"])

    def test_truncated_record_requires_whole_interval(self):
        interval = {"lower": "3.14", "upper": "3.15"}
        self.assertFalse(compare_bound("3.145", interval)["strictly_better_than_entire_interval"])
        self.assertFalse(compare_bound("3.14", interval)["strictly_better_than_entire_interval"])
        self.assertTrue(compare_bound("3.139", interval)["strictly_better_than_entire_interval"])
        self.assertFalse(compare_bound("3.151", interval, "maximize")["novelty_verified"])

    def test_canonical_binding_rejects_smaller_objects(self):
        w = self.square_circles()
        instance = {"id": "csq-2", "family": "circles_in_square", "n": 2,
                    "radii_mode": "equal", "objective": "minimize", "objective_quantity": "container_side"}
        self.assertTrue(verify_instance(w, instance)["valid"])
        w["object_radius"] = "1/2"
        for obj in w["objects"]:
            obj["r"] = "1/2"
        self.assertTrue(verify_witness(w)["valid"])
        self.assertFalse(verify_instance(w, instance)["valid"])

    def test_canonical_binding_preserves_exact_rational_radii(self):
        w = {"family": "heterogeneous_circles_in_square", "n": 2, "container": {"side": "4"},
             "prescribed_radii": ["1/3", "1"],
             "objects": [{"x": "1", "y": "1", "r": "1/3"}, {"x": "3", "y": "1", "r": "1"}]}
        instance = {"id": "prescribed-2", "family": "circles_in_square", "n": 2,
                    "radii_mode": "prescribed", "radii": ["1/3", "1"],
                    "objective": "minimize", "objective_quantity": "container_side"}
        self.assertTrue(verify_instance(w, instance)["valid"])
        w["prescribed_radii"][0] = w["objects"][0]["r"] = "0.33333333333333331"
        self.assertTrue(verify_witness(w)["valid"])
        self.assertFalse(verify_instance(w, instance)["valid"])

    def test_variable_radii_exact_objective_and_fixed_container(self):
        w = {"family": "variable_circles_in_square", "n": 2, "container": {"side": "1"},
             "objects": [{"x": "1/4", "y": "1/4", "r": "1/4"}, {"x": "3/4", "y": "1/4", "r": "1/4"}]}
        result = verify_witness(w)
        self.assertTrue(result["valid"])
        self.assertEqual(result["objective"], "1/2")
        self.assertEqual(result["objective_name"], "sum_radii")
        w["container"]["side"] = "2"
        self.assertFalse(verify_witness(w)["valid"])

    def test_source_angle_format_is_not_silently_ignored(self):
        w = {"family": "squares_in_square", "n": 1, "container": {"side": "2"},
             "objects": [{"x": "0", "y": "0", "angle_degrees": "45"}]}
        self.assertFalse(verify_witness(w)["valid"])


if __name__ == "__main__":
    unittest.main()
