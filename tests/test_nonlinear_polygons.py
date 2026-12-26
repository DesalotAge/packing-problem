import time
import unittest
import numpy as np
from scipy.optimize._numdiff import approx_derivative
from packing_engine.nonlinear_polygons import RotatingSAT

class NonlinearPolygonTests(unittest.TestCase):
    def test_rotating_axis_jacobian(self):
        poses=np.array([[0.,0.,.13],[1.7,.7,-.18],[.8,2.1,.22]])
        for container,sides in [('circle',None),('square',4),('polygon',5)]:
            problem=RotatingSAT(poses,'domino',container,sides,time.process_time()+5)
            point=np.r_[poses.ravel(),5.]
            numeric=approx_derivative(problem.values,point)
            self.assertLess(np.max(np.abs(problem.gradient(point)-numeric)),1e-7)

if __name__=='__main__':unittest.main()
